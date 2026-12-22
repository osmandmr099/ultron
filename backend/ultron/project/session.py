import asyncio
import re
from collections.abc import AsyncIterator

from ..db import Database
from ..llm import GeminiClient, LLMError, OllamaClient
from ..prompts import FINDING_KINDS
from .agent import ProjectAgent
from .workspace import VISIBLE, ProjectError, Workspace

HISTORY_LIMIT = 6


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


class ProjectSession:
    def __init__(self, folder: str, db: Database):
        self.workspace = Workspace(folder)
        self.db = db
        self.findings: list[dict] = []
        self.notes: dict[str, str] = {}
        self.history: list[dict] = []
        self.reviewed = False
        self.lock = asyncio.Lock()

    def describe(self) -> dict:
        root = self.workspace.root
        return {
            "name": root.name, "path": str(root), "files": sorted(self.workspace.files(VISIBLE)),
            "findings": self.findings, "reviewed": self.reviewed, "can_undo": self.workspace.can_undo(), "busy": self.lock.locked(),
        }

    async def agent(self, target: str) -> ProjectAgent:
        settings = self.db.settings()
        if target == "cloud":
            client = thinker = GeminiClient(settings["cloud_model"])
        else:
            client, thinker = OllamaClient(settings["local_model"]), OllamaClient(settings["local_model"], think=True)
        if not await client.ready():
            raise LLMError("This model is not ready. Check the settings.")
        return ProjectAgent(self.workspace, client, thinker, self.findings, self.notes)

    async def follow(self, agent: ProjectAgent, events: AsyncIterator[dict]) -> AsyncIterator[dict]:
        try:
            async for event in events:
                yield event
        finally:
            self.findings, self.notes = agent.findings, agent.notes
            await events.aclose()

    async def review(self, target: str) -> AsyncIterator[dict]:
        agent = await self.agent(target)
        yield {"type": "model", "model": agent.client.model}
        failed = 0
        async for event in self.follow(agent, agent.review()):
            failed += event["type"] == "file_error"
            yield event
        self.reviewed = True
        yield {"type": "token", "text": self.review_summary(failed)}

    def review_summary(self, failed: int = 0) -> str:
        counts = {kind: sum(item["kind"] == kind for item in self.findings) for kind in FINDING_KINDS}
        if not self.findings:
            text = "I read the files and found nothing to fix."
        else:
            text = (
                f"I read every file and found **{plural(counts['error'], 'error')}**, **{plural(counts['missing'], 'missing part')}** "
                f"and **{plural(counts['suggestion'], 'suggestion')}**. Tell me what to do, for example “fix the errors you found”."
            )
        return text + (f" {plural(failed, 'file')} could not be reviewed." if failed else "")

    async def chat(self, text: str, target: str) -> AsyncIterator[dict]:
        agent = await self.agent(target)
        yield {"type": "model", "model": agent.client.model}
        plan = await agent.plan(text)
        if plan["mode"] == "review":
            async for event in self.review(target):
                yield event
            return
        if plan["mode"] == "answer":
            reply = ""
            async for part in agent.answer(text, self.history[-HISTORY_LIMIT:]):
                reply += part
                yield {"type": "token", "text": part}
            self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]
            return
        if plan["mode"] == "fix" and not self.reviewed:
            async for event in self.follow(agent, agent.review()):
                yield event
            self.reviewed = True
        if not agent.steps(plan):
            yield {"type": "token", "text": self.nothing_to_do(plan)}
            return
        changed, failed, created, already, unsolved = [], [], [], [], []
        async for event in self.follow(agent, agent.work(plan)):
            if event["type"] == "change" and not event["before"]:
                created.append(event["file"])
            if event["type"] == "checkpoint":
                changed = event["files"]
            elif event["type"] == "step" and event["state"] == "failed":
                failed.append(event["message"])
            elif event["type"] == "step":
                already += event.get("already", [])
                unsolved += event.get("open", [])
            yield event
        summary = self.work_summary(changed, failed, created, already, unsolved)
        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": summary}]
        yield {"type": "token", "text": summary}

    @staticmethod
    def nothing_to_do(plan: dict) -> str:
        if plan["mode"] == "change":
            return "Which file should I change? Please name it, for example “make the buttons in style.css rounder”."
        return "There is nothing like that in the list. Ask me to review the project again to look for new findings."

    def work_summary(self, changed: list[str], failed: list[str], created: list[str], already: list[str], unsolved: list[str]) -> str:
        if changed:
            lines = [f"I changed {plural(len(changed), 'file')}: {', '.join(f'`{name}`' for name in changed)}."]
        else:
            lines = ["I did not change any file."]
        lines += list(dict.fromkeys(failed))
        if already:
            lines.append(f"Already done, so I removed it from the list: {'; '.join(dict.fromkeys(already))}.")
        if unsolved:
            lines.append(f"I could not find a change for: {'; '.join(dict.fromkeys(unsolved))}. Tell me exactly what you want, or remove it from the list.")
        if created:
            lines.append(f"Check the text in {', '.join(f'`{name}`' for name in created)}. Names, phone numbers and addresses in new files are made up.")
        if self.findings:
            lines.append(f"{plural(len(self.findings), 'finding')} still in the list.")
        if changed:
            lines.append("Open the page to check the result. **Undo** brings the old files back.")
        return re.sub(r"\n{3,}", "\n\n", "\n\n".join(lines))

    def dismiss(self, finding_id: int) -> dict:
        self.findings = [item for item in self.findings if item["id"] != finding_id]
        return self.describe()

    def undo(self) -> dict:
        result = self.workspace.undo()
        touched = set(result["restored"])
        self.findings = [item for item in self.findings if item["file"] not in touched]
        self.reviewed = False
        return {**self.describe(), **result}


async def safely(session: ProjectSession, events: AsyncIterator[dict]) -> AsyncIterator[dict]:
    async with session.lock:
        try:
            async for event in events:
                yield event
        except (LLMError, ProjectError, OSError) as error:
            yield {"type": "error", "message": str(error)}
        finally:
            await events.aclose()
        yield {"type": "done", **{key: value for key, value in session.describe().items() if key in ("files", "findings", "can_undo")}}
