import re
from collections import Counter
from collections.abc import AsyncIterator
from difflib import SequenceMatcher
from itertools import count

from ..llm import LLMError, complete, complete_json
from ..prompts import CREATE, EDIT, FINDING_KINDS, PROJECT_ANSWER, PROJECT_PLAN, PROJECT_PLAN_SCHEMA, RECHECK, RECHECK_SCHEMA, REVIEW, REVIEW_SCHEMA, SUGGEST
from . import checks, spelling
from .workspace import VISIBLE, ProjectError, Workspace

REVIEWED = (".html", ".css", ".js", ".mjs", ".ts", ".jsx", ".tsx", ".py", ".vue", ".php", ".java", ".cs", ".go", ".rs", ".sql")
PAGES = (".html", ".css", ".jsx", ".tsx", ".vue")
SCRIPTS = (".js", ".mjs", ".ts", ".jsx", ".tsx", ".py", ".vue", ".php", ".java", ".cs", ".go", ".rs")
FENCE = re.compile(r"```[^\n]*\n(.*?)\n?```", re.DOTALL)
FENCE_LINE = re.compile(r"^[ \t]*```.*$", re.MULTILINE)
CUT_OFF = "The answer of the model was cut off, so nothing was saved."
WHOLE_PROJECT = 9000
_ids = count(1)


def numbered(text: str) -> str:
    return "\n".join(f"{number:>3} {line}" for number, line in enumerate(text.splitlines(), 1))


def listed(findings: list[dict]) -> str:
    return "\n".join(f"- line {item['line']} ({item['kind']}): {item['title']}. {item['detail']}" for item in findings) or "- none"


def document_from(answer: str) -> str:
    fences = list(FENCE_LINE.finditer(answer))
    wrapped = answer.lstrip().startswith("```") or fences and re.match(r"\s*```(?:markdown|md)\b", fences[0].group())
    if not wrapped:
        return answer.strip("\n") + "\n"
    if len(fences) % 2:
        raise ProjectError(CUT_OFF)
    return answer[fences[0].end():fences[-1].start()].strip("\n") + "\n"


def code_from(answer: str, has_fences: bool = False) -> str:
    if has_fences:
        return document_from(answer)
    match = FENCE.search(answer)
    if not match and answer.lstrip().startswith("```"):
        raise ProjectError(CUT_OFF)
    text = match.group(1) if match else answer
    return text.strip("\n") + "\n"


def moved_line(line: int, before: str, after: str) -> int:
    for tag, start, end, new_start, new_end in SequenceMatcher(None, before.splitlines(), after.splitlines(), autojunk=False).get_opcodes():
        if start <= line - 1 < end:
            return new_start + (line - 1 - start if tag == "equal" else 0) + 1
    return line


def visible_numbers(page: str) -> Counter:
    text = re.sub(r"<(script|style)\b.*?</\1>|<[^>]*>", " ", page, flags=re.DOTALL | re.IGNORECASE)
    return Counter(float(number) for number in re.findall(r"\d+(?:\.\d+)?", text))


def changed_numbers(before: str, after: str) -> str:
    old, new = visible_numbers(before), visible_numbers(after)
    lost, added = old - new, new - old
    if not lost or not added:
        return ""
    return f"{', '.join(f'{number:g}' for number in lost)} became {', '.join(f'{number:g}' for number in added)}"


class ProjectAgent:
    def __init__(self, workspace: Workspace, client, thinker=None, findings: list[dict] | None = None, notes: dict[str, str] | None = None):
        self.workspace = workspace
        self.client = client
        self.thinker = thinker or client
        self.findings = findings or []
        self.notes = notes or {}

    def sources(self) -> dict[str, str]:
        result = {}
        for name in self.workspace.files():
            try:
                result[name] = self.workspace.read(name)
            except ProjectError:
                continue
        return result

    def outline(self, sources: dict[str, str]) -> str:
        return checks.outline(sources, self.workspace.files(VISIBLE))

    async def ask(self, prompt: str, message: str, schema: dict | None = None, client=None):
        client = client or self.client
        messages = [{"role": "system", "content": prompt}, {"role": "user", "content": message}]
        return await (complete_json(client, messages, schema) if schema else complete(client, messages))

    async def inspect(self, name: str, message: str) -> dict:
        if name.endswith(SCRIPTS) and self.thinker is not self.client:
            try:
                return await self.ask(REVIEW.render(), message, REVIEW_SCHEMA, self.thinker)
            except LLMError:
                pass
        return await self.ask(REVIEW.render(), message, REVIEW_SCHEMA)

    def add(self, item: dict) -> dict:
        item["id"] = next(_ids)
        self.findings.append(item)
        return item

    async def review(self, names: list[str] | None = None, suggest: bool = True) -> AsyncIterator[dict]:
        sources = self.sources()
        known = checks.run(self.workspace, sources)
        targets = [name for name in sources if name.endswith(REVIEWED) and (not names or name in names)]
        self.findings = [item for item in self.findings if item["file"] not in targets or (not suggest and item["kind"] == "suggestion")]
        for index, name in enumerate(targets, 1):
            yield {"type": "reading", "file": name, "index": index, "total": len(targets)}
            for item in (item for item in known if item["file"] == name):
                if not self.repeated(item):
                    yield {"type": "finding", "finding": self.add(item)}
            earlier = "\n".join(f"- {file}: {note}" for file, note in self.notes.items() if file != name) or "- none"
            content = f"Current file: {name}\n{numbered(sources[name])}"
            outline = f"Project outline:\n{self.outline(sources)}"
            try:
                result = await self.inspect(
                    name,
                    f"{outline}\n\nNotes from earlier files:\n{earlier}\n\nProblems that the tool already found in this file:\n{listed(self.about(name))}\n\n{content}"
                )
                for item in self.accept(name, sources[name], result["findings"][:8]):
                    yield {"type": "finding", "finding": item}
                if suggest and name.endswith(PAGES):
                    advice = await self.ask(SUGGEST.render(), f"{outline}\n\nKnown problems:\n{listed(self.about(name))}\n\n{content}", REVIEW_SCHEMA)
                    for item in self.accept(name, sources[name], [{**item, "kind": "suggestion"} for item in advice["findings"][:2]]):
                        yield {"type": "finding", "finding": item}
            except LLMError as error:
                yield {"type": "file_error", "file": name, "message": str(error)}
                continue
            self.notes[name] = " ".join(result["note"].split())[:300]
            yield {"type": "note", "file": name, "note": self.notes[name]}

    def about(self, name: str) -> list[dict]:
        return [item for item in self.findings if item["file"] == name]

    def accept(self, name: str, text: str, reported: list[dict]) -> list[dict]:
        total = len(text.splitlines())
        items = [{**found, "line": min(max(found["line"], 1), total), "file": name, "source": "model", "target": None} for found in reported]
        return [self.add(item) for item in items if not self.repeated(item)]

    def repeated(self, item: dict) -> bool:
        return any(
            known["file"] == item["file"] and known["line"] == item["line"]
            and (known["source"] == "check" or item["kind"] == "suggestion" or SequenceMatcher(None, known["title"].lower(), item["title"].lower()).ratio() > 0.6)
            for known in self.findings
        )

    async def plan(self, text: str) -> dict:
        names = "\n".join(f"- {name}" for name in self.workspace.files())
        counts = ", ".join(f"{sum(item['kind'] == kind for item in self.findings)} {kind}" for kind in FINDING_KINDS)
        message = f"Files:\n{names}\nFindings: {counts}\n\nInput: {text[:2000]}"
        plan = await self.ask(PROJECT_PLAN.render(), message, PROJECT_PLAN_SCHEMA)
        plan["files"] = [name for name in map(self.known_name, plan["files"]) if name]
        return plan

    def known_name(self, name: str) -> str | None:
        name = name.replace("\\", "/").removeprefix("./")
        existing = self.workspace.files()
        if name in existing:
            return name
        similar = [file for file in existing if file.rsplit("/", 1)[-1].lower() == name.rsplit("/", 1)[-1].lower()]
        if similar:
            return similar[0]
        try:
            self.workspace.locate(name)
        except ProjectError:
            return None
        return name

    def steps(self, plan: dict) -> list[dict]:
        if plan["mode"] == "change":
            return [{"action": "edit" if self.workspace.exists(name) else "create", "file": name, "findings": []} for name in plan["files"]]
        kinds = plan["kinds"] or FINDING_KINDS
        chosen = [item for item in self.findings if item["kind"] in kinds and (not plan["files"] or item["file"] in plan["files"])]
        created = list(dict.fromkeys(item["target"] for item in chosen if item.get("target")))
        edited = list(dict.fromkeys(item["file"] for item in chosen if not item.get("target")))
        edits = [{"action": "edit", "file": name, "findings": [item for item in chosen if item["file"] == name and not item.get("target")]} for name in edited]
        return edits + [{"action": "create", "file": name, "findings": [item for item in chosen if item.get("target") == name]} for name in created]

    async def rewrite(self, name: str, findings: list[dict], instruction: str, guard: bool, client=None) -> tuple[str, str]:
        sources = self.sources()
        before = sources[name]
        message = (
            f"Project outline:\n{self.outline(sources)}\n\nRequest: {instruction}\n\nProblems to solve in this file:\n{listed(findings)}\n\n"
            f"Current file: {name}\n```\n{before}```"
        )
        has_fences = name.endswith(".md") or "```" in before
        after = code_from(await self.ask(EDIT.render(), message, client=client), has_fences)
        mistakes = self.mistakes(name, before, after, sources, guard) + self.unsolved(name, after, sources, findings)
        if mistakes:
            notes = "\n".join(f"- {mistake}" for mistake in mistakes)
            after = code_from(await self.ask(EDIT.render(), f"{message}\n\nYour last version has these mistakes. Avoid them:\n{notes}"), has_fences)
        if len(after) < len(before) * 0.5:
            raise ProjectError(f"The new version of {name} looked incomplete, so it was not saved.")
        if mistakes and self.newly_broken(name, after, sources):
            raise ProjectError(f"The new version of {name} would break something ({self.newly_broken(name, after, sources)[0]['title']}), so it was not saved.")
        if guard and mistakes and name.endswith(".html") and changed_numbers(before, after):
            raise ProjectError(f"The new version of {name} would change numbers on the page ({changed_numbers(before, after)}), so it was not saved.")
        return before, after

    def mistakes(self, name: str, before: str, after: str, sources: dict[str, str], guard: bool) -> list[str]:
        found = [f"line {item['line']}: {item['title']}. {item['detail']}" for item in self.newly_broken(name, after, sources)]
        if guard and name.endswith(".html") and changed_numbers(before, after):
            found.append(f"Numbers on the page changed: {changed_numbers(before, after)}. Keep every price, date and phone number as it was.")
        if name.endswith(".css"):
            found += [f"{word} is not a CSS property." for word in spelling.unknown_properties(after) - spelling.unknown_properties(before)]
        return found

    def unsolved(self, name: str, after: str, sources: dict[str, str], findings: list[dict]) -> list[str]:
        titles = {item["title"] for item in findings if item["source"] == "check"}
        found = [item for item in checks.run(self.workspace, {**sources, name: after}) if item["file"] == name and item["title"] in titles]
        return [f"line {item['line']}: {item['title']} (this problem is still there). {item['detail']}" for item in found]

    def newly_broken(self, name: str, after: str, sources: dict[str, str]) -> list[dict]:
        old = {item["title"] for item in checks.run(self.workspace, sources)}
        return [item for item in checks.run(self.workspace, {**sources, name: after}) if item["title"] not in old]

    async def create(self, name: str, findings: list[dict], instruction: str) -> str:
        sources = self.sources()
        suffix = name[name.rfind("."):]
        same = [file for file in sources if file.endswith(suffix)] or [item["file"] for item in findings] or list(sources)
        message = (
            f"Project outline:\n{self.outline(sources)}\n\nMissing file: {name}\nRequest: {instruction}\nWhy it is needed: {listed(findings)}"
            + (f"\n\nExample file: {same[0]}\n```\n{sources[same[0]]}```" if same else "")
        )
        return code_from(await self.ask(CREATE.render(), message), name.endswith(".md"))

    async def work(self, plan: dict) -> AsyncIterator[dict]:
        self.workspace.begin()
        changed: list[str] = []
        steps = self.steps(plan)
        yield {"type": "plan", "steps": [{"action": step["action"], "file": step["file"], "count": len(step["findings"])} for step in steps]}
        try:
            async for event in self.improve(plan, steps, changed):
                yield event
        finally:
            checkpoint = self.workspace.finish()
        yield {"type": "checkpoint", "checkpoint": checkpoint, "files": changed}

    async def improve(self, plan: dict, steps: list[dict], changed: list[str]) -> AsyncIterator[dict]:
        async for event in self.carry_out(steps, plan["instruction"], changed, plan["mode"] == "fix"):
            yield event
        scripts = [name for name in changed if name.endswith(SCRIPTS)]
        if scripts and plan["mode"] == "fix" and "error" in (plan["kinds"] or FINDING_KINDS):
            yield {"type": "verifying", "files": scripts}
            async for event in self.review(scripts, suggest=False):
                yield event
            remaining = self.steps({**plan, "mode": "fix", "kinds": ["error", "missing"], "files": scripts})
            if remaining:
                yield {"type": "plan", "steps": [{"action": step["action"], "file": step["file"], "count": len(step["findings"])} for step in remaining]}
                async for event in self.carry_out(remaining, "Solve every listed problem.", changed):
                    yield event

    async def carry_out(self, steps: list[dict], instruction: str, changed: list[str], guard: bool = True) -> AsyncIterator[dict]:
        for index, step in enumerate(steps):
            name, findings = step["file"], step["findings"]
            yield {"type": "step", "index": index, "state": "running"}
            try:
                if step["action"] == "create" and self.workspace.exists(name):
                    before = after = ""
                elif step["action"] == "create":
                    before, after = "", await self.create(name, findings, instruction)
                else:
                    before, after = await self.rewrite(name, findings, instruction, guard)
                already = []
                if after == before and findings:
                    already = [item for item in findings if await self.is_done(name, item)]
                    self.drop(already)
                    findings = [item for item in findings if item not in already]
                    if findings:
                        before, after = await self.rewrite(name, findings, "Make this change now. The file does not have it yet.", guard, self.thinker)
                if after != before:
                    self.workspace.write(name, after)
                    if name not in changed:
                        changed.append(name)
                    yield {"type": "change", "file": name, "before": before, "after": after}
                    self.drop([item for item in findings if item["source"] != "check" or await self.is_done(name, item)])
                    already += await self.refresh(name, before, after)
                    state = "done"
                else:
                    state = "unchanged" if findings or not already else "already"
                open_titles = [item["title"] for item in findings] if state == "unchanged" else []
                yield {"type": "step", "index": index, "state": state, "already": [item["title"] for item in already], "open": open_titles}
            except (LLMError, ProjectError) as error:
                yield {"type": "step", "index": index, "state": "failed", "message": str(error)}

    def drop(self, solved: list[dict]) -> None:
        ids = {item["id"] for item in solved}
        self.findings = [item for item in self.findings if item["id"] not in ids]

    async def is_done(self, name: str, item: dict) -> bool:
        if item["source"] == "check":
            return item["title"] not in {known["title"] for known in checks.run(self.workspace, self.sources()) if known["file"] == name}
        message = f"File: {name}\n{numbered(self.workspace.read(name))}\n\nItem: {item['title']}. {item['detail']}"
        try:
            return (await self.ask(RECHECK.render(), message, RECHECK_SCHEMA))["state"] == "done"
        except LLMError:
            return False

    async def refresh(self, name: str, before: str, after: str) -> list[dict]:
        solved = []
        for item in self.about(name):
            if await self.is_done(name, item):
                solved.append(item)
            else:
                item["line"] = moved_line(item["line"], before, after)
        self.drop(solved)
        return solved

    async def answer(self, text: str, history: list[dict]) -> AsyncIterator[str]:
        sources = self.sources()
        words = set(re.findall(r"\w{3,}", text.lower()))
        ranked = sorted(sources, key=lambda name: -len(words & set(re.findall(r"\w{3,}", f"{name} {sources[name]}".lower()))))
        parts, used = [], 0
        for name in ranked:
            if used + len(sources[name]) <= WHOLE_PROJECT:
                parts.append(f"File: {name}\n{numbered(sources[name])}")
                used += len(sources[name])
        context = f"Outline:\n{self.outline(sources)}\n\nFindings:\n" + "\n".join(f"- {i['file']} line {i['line']}: {i['title']}" for i in self.findings)
        messages = [{"role": "system", "content": PROJECT_ANSWER.render()}, *history, {"role": "user", "content": f"{context}\n\n" + "\n\n".join(parts) + f"\n\nQuestion: {text}"}]
        async for part in self.client.stream(messages):
            yield part
