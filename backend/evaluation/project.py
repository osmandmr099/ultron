import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
os.environ["ULTRON_DATA_DIR"] = tempfile.mkdtemp(prefix="ultron-eval-")

from ultron.config import DEFAULT_SETTINGS
from ultron.llm import OllamaClient
from ultron.project import structure
from ultron.project.agent import ProjectAgent
from ultron.project.workspace import Workspace

PROJECTS = {
    "kahve-duragi": HERE.parents[1] / "examples" / "kahve-duragi",
    "reading-list": HERE / "projects" / "reading-list",
    "club-page": HERE / "projects" / "club-page",
}


def loop_is_safe(text: str) -> bool:
    return not re.search(r"<=\s*cart\.length", text) and "clearCart" in text


def filled(name: str):
    return lambda text: bool(re.search(name + r"\([^)]*\)\s*\{\s*[^\s}]", text))


ISSUES = {
    "kahve-duragi": [
        ("Wrong stylesheet name", "index.html", (6, 6), r"styles?\.css", lambda t: "css/style.css" in t),
        ("No viewport on the home page", "index.html", (1, 8), r"viewport|mobile", lambda t: "viewport" in t),
        ("Contact page is missing", "index.html", (13, 13), r"contact", "contact.html"),
        ("Photo has no alternative text", "index.html", (22, 22), r"\balt\b|alternative", lambda t: bool(re.search(r"<img[^>]*\balt=", t))),
        ("Misspelled button class", "menu.html", (16, 18), r"['\"“‘`]ad['\"”’`]|class", lambda t: 'class="ad"' not in t and t.count('class="add"') == 3),
        ("Price is added as text", "js/cart.js", (1, 33), r"string|text .*number|number|numeric|concat|parse", lambda t: bool(re.search(r"Number\(|parseFloat\(|parseInt\(|\+button\.dataset\.price|\+\s*price|\+cart\[", t))),
        ("Loop runs one time too many", "js/cart.js", (8, 14), r"loop|<=|bound|index|off.by", loop_is_safe),
        ("Wrong list id", "js/cart.js", (17, 17), r"cart-item", lambda t: "'cart-item'" not in t and "cart-items" in t),
        ("Misspelled textContent", "js/cart.js", (21, 21), r"textConten", lambda t: not re.search(r"textConten\b", t)),
        ("Clear function is empty", "js/cart.js", (27, 28), r"clearCart|empty", filled("clearCart")),
        ("Missing semicolon", "css/style.css", (15, 18), r"semicolon", lambda t: bool(re.search(r"color:\s*inherit\s*;", t))),
        ("Misspelled background", "css/style.css", (22, 22), r"backgroud", lambda t: "backgroud" not in t),
        ("Menu does not fit phones", "css/style.css", (32, 36), r"responsive|mobile|small|screen|auto-fi|media", lambda t: bool(re.search(r"auto-fi|@media", t))),
    ],
    "reading-list": [
        ("Misspelled button tag", "index.html", (14, 14), r"buton", lambda t: "buton" not in t),
        ("About page is missing", "index.html", (18, 18), r"about", "about.html"),
        ("Wrong script name", "index.html", (19, 19), r"scripts\.js", lambda t: 'src="script.js"' in t),
        ("Assignment instead of comparison", "script.js", (4, 4), r"assign|compar|===|==", lambda t: not re.search(r"length = 0\)", t)),
        ("Sum has no start value", "script.js", (5, 5), r"initial|start|reduce", lambda t: bool(re.search(r"\.pages\s*,\s*0\s*\)", t))),
        ("Remove function is empty", "script.js", (9, 10), r"removeBook|empty", filled("removeBook")),
        ("Misspelled title", "script.js", (17, 17), r"titel", lambda t: "titel" not in t),
        ("Form reloads the page", "script.js", (24, 27), r"preventDefault|reload|default", lambda t: "preventDefault" in t),
        ("Misspelled color", "styles.css", (5, 5), r"colour", lambda t: "colour" not in t),
        ("Invalid color value", "styles.css", (14, 14), r"eeeee|color|hex", lambda t: not re.search(r"#eeeee\b", t)),
    ],
    "club-page": [
        ("Misspelled src attribute", "index.html", (11, 11), r"\bscr\b", lambda t: "scr=" not in t.replace("<script", "") and 'src="logo.svg"' in t),
        ("Rules page is missing", "index.html", (18, 18), r"rules", "rules.html"),
        ("Timer runs at once", "club.js", (7, 10), r"setTimeout|immediately|hideMessage\(\)", lambda t: "setTimeout(hideMessage()" not in t),
        ("Fee is not returned", "club.js", (12, 15), r"return", lambda t: bool(re.search(r"return\s+(?:seats|price|Number|parse)", t))),
        ("Arrow instead of comparison", "club.js", (17, 19), r"=>|>=|compar|arrow", lambda t: "count => 20" not in t),
        ("Missing await", "club.js", (23, 24), r"await|promise", lambda t: bool(re.search(r"await response\.json\(\)", t))),
        ("Rows are never added", "club.js", (24, 28), r"append|added|insert", lambda t: bool(re.search(r"\.(?:append|appendChild)\(row\)", t))),
        ("Misspelled value", "club.js", (32, 32), r"valeu", lambda t: "valeu" not in t),
        ("Width has no unit", "theme.css", (3, 3), r"unit|px|700", lambda t: bool(re.search(r"max-width:\s*700(?:px|rem|em)", t))),
        ("Misspelled border", "theme.css", (11, 11), r"boder", lambda t: "boder" not in t),
        ("Missing semicolon in hover", "theme.css", (15, 16), r"semicolon", lambda t: bool(re.search(r"#1b3d5e\s*;", t))),
    ],
}


def was_found(issue: tuple, findings: list[dict]) -> bool:
    _, name, (first, last), pattern, _ = issue
    return any(
        item["file"] == name and first - 1 <= item["line"] <= last + 1 and re.search(pattern, f"{item['title']} {item['detail']}", re.IGNORECASE)
        for item in findings
    )


def was_fixed(issue: tuple, workspace: Workspace) -> bool:
    _, name, _, _, check = issue
    if isinstance(check, str):
        return workspace.exists(check)
    text = workspace.read(name)
    return not structure.problem(name, text) and check(text)


async def run(project: str, verbose: bool) -> dict:
    folder = Path(tempfile.mkdtemp()) / project
    shutil.copytree(PROJECTS[project], folder)
    workspace = Workspace(str(folder))
    assert not any(was_fixed(issue, workspace) for issue in ISSUES[project])
    agent = ProjectAgent(workspace, OllamaClient(DEFAULT_SETTINGS["local_model"]), OllamaClient(DEFAULT_SETTINGS["local_model"], think=True))
    started = time.perf_counter()
    async for _ in agent.review():
        pass
    reviewed = time.perf_counter()
    findings = [dict(item) for item in agent.findings]
    found = {issue[0]: was_found(issue, findings) for issue in ISSUES[project]}
    extra = [item for item in findings if not any(was_found(issue, [item]) for issue in ISSUES[project])]
    async for event in agent.work({"mode": "fix", "kinds": [], "files": [], "instruction": "Solve every finding."}):
        if event["type"] == "finding":
            findings.append(dict(event["finding"]))
        if verbose and event.get("message"):
            print("   ", event)
    second = {issue[0]: was_found(issue, findings) for issue in ISSUES[project]}
    fixed = {issue[0]: was_fixed(issue, workspace) for issue in ISSUES[project]}
    if verbose:
        for name in found:
            print(f"  {'found ' if found[name] else 'later ' if second[name] else 'MISSED'} {'fixed ' if fixed[name] else 'NOT FIXED'}  {name}")
        for item in extra:
            print(f"  other  {item['source']} {item['file']}:{item['line']} {item['kind']}: {item['title']} | {item['detail']}")
        print(f"  folder {folder}")
    return {"found": found, "found_after_fixing": second, "fixed": fixed, "other": extra, "review_seconds": reviewed - started, "fix_seconds": time.perf_counter() - reviewed}


async def main() -> None:
    parser = argparse.ArgumentParser(description="Measure how many known issues the project agent finds and fixes")
    parser.add_argument("projects", nargs="*", default=list(PROJECTS))
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    report = {}
    for project in args.projects:
        runs = [await run(project, not args.quiet) for _ in range(args.repeats)]
        report[project] = runs
        total = len(ISSUES[project])
        for index, item in enumerate(runs, 1):
            print(
                f"{project} run {index}: found {sum(item['found'].values())}/{total} at first and {sum(item['found_after_fixing'].values())}/{total} in all, fixed {sum(item['fixed'].values())}/{total}, "
                f"other findings {len(item['other'])}, review {item['review_seconds']:.0f}s, fix {item['fix_seconds']:.0f}s", flush=True,
            )
    if args.save:
        (HERE / "results").mkdir(exist_ok=True)
        (HERE / "results" / "projects.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
