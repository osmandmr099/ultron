import argparse
import asyncio
import json
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from ultron.config import DEFAULT_SETTINGS
from ultron.llm import GeminiClient, OllamaClient, complete
from ultron.prompts import PROMPT_VERSIONS

COLUMNS = {
    "correct_format": "Correct format",
    "main_label": "Main label correct",
    "all_fields": "All fields correct",
    "consistency": "Consistent",
}


def normalize(key: str, value):
    if key == "target":
        text = str(value).strip().lower().rstrip("/")
        return text.removeprefix("https://").removeprefix("http://").removeprefix("www.")
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    if isinstance(value, str) and key in ("delay_minutes", "day_offset") and value.strip().isdigit():
        return int(value)
    return value


def parse(text: str) -> tuple[dict | None, bool]:
    stripped = text.strip()
    fenced = stripped.startswith("```")
    if fenced:
        stripped = stripped.strip("`").removeprefix("json").strip()
    try:
        result = json.loads(stripped)
    except ValueError:
        return None, False
    return (result, not fenced) if isinstance(result, dict) else (None, False)


def score(expected: dict, text: str) -> dict:
    result, clean = parse(text)
    if result is None:
        return {"correct_format": False, "main_label": False, "all_fields": False, "answer": None}
    values = {key: normalize(key, result.get(key)) for key in expected}
    matches = [values[key] == expected[key] for key in expected]
    typed = all(type(result.get(key)) is type(value) for key, value in expected.items())
    return {"correct_format": clean and typed, "main_label": matches[0], "all_fields": all(matches), "answer": values}


def summarize(rows: list[dict], mean_seconds: float) -> dict:
    groups = [[score(row["expected"], output) for output in row["outputs"]] for row in rows]
    flat = [item for group in groups for item in group]
    summary = {name: sum(item[name] for item in flat) / len(flat) for name in ("correct_format", "main_label", "all_fields")}
    stable = [group[0]["answer"] is not None and all(item["answer"] == group[0]["answer"] for item in group) for group in groups]
    return {**summary, "consistency": sum(stable) / len(stable), "mean_seconds": mean_seconds, "rows": rows}


async def evaluate(client, task: str, version: str, cases: list[dict], repeats: int, temperature: float) -> dict:
    prompt = PROMPT_VERSIONS[task][version]
    rows, seconds = [], []
    for case in cases:
        outputs = []
        for _ in range(repeats):
            started = time.perf_counter()
            messages = [{"role": "system", "content": prompt}, {"role": "user", "content": f"Input: {case['input']}"}]
            outputs.append(await complete(client, messages, temperature=temperature))
            seconds.append(time.perf_counter() - started)
        rows.append({**case, "outputs": outputs})
    return summarize(rows, sum(seconds) / len(seconds))


def as_table(report: dict) -> str:
    lines = [
        f"Model: {report['model']}. Date: {report['date']}. Repeats: {report['repeats']}. Temperature: {report['temperature']}.",
        "",
        "| Task | Prompt | " + " | ".join(COLUMNS.values()) + " | Seconds |",
        "|---" * (len(COLUMNS) + 3) + "|",
    ]
    for task, versions in report["tasks"].items():
        for version, result in versions.items():
            numbers = " | ".join(f"{result[name]:.0%}" for name in COLUMNS)
            lines.append(f"| {task} | {version} | {numbers} | {result['mean_seconds']:.2f} |")
    return "\n".join(lines) + "\n"


def save(report: dict, folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / f"{name}.md").write_text(as_table(report), encoding="utf-8")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Compare zero-shot, few-shot and refined prompts")
    parser.add_argument("--target", choices=["local", "cloud"], default="local")
    parser.add_argument("--task", choices=["router", "action"])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--rescore", type=Path, help="score a saved result file again without asking the model")
    parser.add_argument("--output", type=Path, default=HERE / "results")
    args = parser.parse_args()

    if args.rescore:
        report = json.loads(args.rescore.read_text(encoding="utf-8"))
        for versions in report["tasks"].values():
            for version, result in versions.items():
                versions[version] = summarize(result["rows"], result["mean_seconds"])
        save(report, args.rescore.parent, args.rescore.stem)
        print(as_table(report))
        return

    local = args.target == "local"
    model = DEFAULT_SETTINGS["local_model" if local else "cloud_model"]
    client = OllamaClient(model) if local else GeminiClient(model)
    cases = json.loads((HERE / "testset.json").read_text(encoding="utf-8"))
    report = {"model": model, "date": date.today().isoformat(), "repeats": args.repeats, "temperature": args.temperature, "tasks": {}}

    for task in [args.task] if args.task else list(cases):
        report["tasks"][task] = {}
        for version in PROMPT_VERSIONS[task]:
            result = await evaluate(client, task, version, cases[task][:args.limit], args.repeats, args.temperature)
            report["tasks"][task][version] = result
            save(report, args.output, f"{args.target}-{args.task or 'all'}")
            print(f"{task} {version}: all fields {result['all_fields']:.0%}, correct format {result['correct_format']:.0%}", flush=True)

    print(as_table(report))


if __name__ == "__main__":
    asyncio.run(main())
