from collections.abc import AsyncIterator

from . import actions, memory, news
from .db import Database
from .llm import GeminiClient, LLMError, OllamaClient, complete
from .prompts import ANSWER_PROMPTS, DEBUG_ANALYSIS, VOICE_CHAT
from .router import Route, decide

HISTORY_LIMIT = 12


class Assistant:
    def __init__(self, db: Database):
        self.db = db

    def clients(self) -> tuple[OllamaClient, GeminiClient]:
        settings = self.db.settings()
        return OllamaClient(settings["local_model"]), GeminiClient(settings["cloud_model"])

    def history(self, conversation_id: int, for_cloud: bool) -> list[dict]:
        rows = [row for row in self.db.messages(conversation_id) if row["content"]]
        if for_cloud:
            rows = [row for row in rows if not row["private"]]
        recent = rows[-HISTORY_LIMIT:]
        while recent and recent[0]["role"] == "assistant":
            recent.pop(0)
        return [{"role": row["role"], "content": row["content"]} for row in recent]

    def backup(self, client, local, cloud, mode: str, private: bool, local_ready: bool, cloud_ready: bool):
        if mode != "auto":
            return None
        if client is cloud and local_ready:
            return local
        if client is local and cloud_ready and not private:
            return cloud
        return None

    async def answer(self, client, route: Route, text: str, past: list[dict], voice: bool) -> AsyncIterator[dict]:
        extra = memory.as_context(self.db, for_cloud=client.name == "cloud")
        question = text
        if route.intent == "debug" and ("\n" in text or len(text) > 80):
            yield {"type": "status", "status": "analyzing"}
            analysis = await complete(client, [
                {"role": "system", "content": DEBUG_ANALYSIS.render()}, *past, {"role": "user", "content": text},
            ])
            question = f"{text}\n\n<analysis>\n{analysis}\n</analysis>"
        design = ANSWER_PROMPTS.get(route.intent, ANSWER_PROMPTS["chat"])
        if voice and route.intent in ("chat", "explain"):
            design = VOICE_CHAT
        prompt = design.render(extra)
        messages = [{"role": "system", "content": prompt}, *past, {"role": "user", "content": question}]
        async for part in client.stream(messages):
            yield {"type": "token", "text": part}

    async def tasks(self, text: str, route: Route, client) -> list[dict]:
        found = []
        if route.intent != "news" and actions.may_have_several(text):
            try:
                found = await actions.split(text, client)
            except LLMError:
                found = []
        if len(found) > 1 and any(task["kind"] == "action" for task in found):
            return [{**task, "state": "waiting"} for task in found]
        return [{"kind": "action", "text": text, "state": "waiting"}] if route.intent == "action" else []

    async def carry_out(self, tasks: list[dict], client, route: Route, past: list[dict], voice: bool) -> AsyncIterator[dict]:
        several = len(tasks) > 1
        for index, task in enumerate(tasks):
            task["state"] = "running"
            if several:
                yield {"type": "tasks", "tasks": tasks}
            if index:
                yield {"type": "token", "text": "\n\n"}
            if task["kind"] == "action":
                content, action = await actions.interpret(self.db, task["text"], client, route.private)
                if action:
                    yield {"type": "action", "action": action}
                yield {"type": "token", "text": content}
            else:
                async for event in self.answer(client, Route(**{**route.as_dict(), "intent": "chat"}), task["text"], past, voice):
                    yield event
            task["state"] = "done"
        if several:
            yield {"type": "tasks", "tasks": tasks}

    async def reply(self, text: str, conversation_id: int | None, mode: str, intent: str | None, voice: bool = False) -> AsyncIterator[dict]:
        db = self.db
        settings = db.settings()
        local, cloud = self.clients()
        local_ready, cloud_ready = await local.ready(), await cloud.ready()
        if conversation_id is None:
            conversation_id = db.create_conversation(text)
        yield {"type": "conversation", "id": conversation_id}

        route = await decide(text, mode, intent, local, local_ready, cloud_ready)
        client = local if route.target == "local" else cloud
        past = {name: self.history(conversation_id, name == "cloud") for name in ("local", "cloud")}
        db.add_message(conversation_id, "user", text, route.private)

        meta = {"route": route.as_dict(), "model": client.model}
        yield {"type": "route", **meta}

        content, stored = "", False
        try:
            tasks = await self.tasks(text, route, client)
            if tasks:
                meta["tasks"] = tasks
                async for event in self.carry_out(tasks, client, route, past[client.name], voice):
                    if event["type"] == "action":
                        meta.setdefault("actions", []).append(event["action"])
                    content += event.get("text", "")
                    yield event
                if meta["model"] != client.model:
                    meta["model"] = client.model
                    yield {"type": "route", **meta}
            elif route.intent == "news":
                yield {"type": "status", "status": "reading_news"}
                order = [cloud, local] if cloud_ready and mode != "local" else [local]
                digest = news.saved(db) or await news.generate(db, order)
                content = news.as_markdown(digest)
                meta["model"] = digest["model"]
                yield {"type": "route", **meta}
                yield {"type": "token", "text": content}
            else:
                try:
                    async for event in self.answer(client, route, text, past[client.name], voice):
                        if event["type"] == "token" and meta["model"] != client.model:
                            meta["model"] = client.model
                            yield {"type": "route", **meta}
                        content += event.get("text", "")
                        yield event
                except LLMError:
                    spare = self.backup(client, local, cloud, mode, route.private, local_ready, cloud_ready)
                    if content or not spare:
                        raise
                    route.target, route.reason = spare.name, "fallback"
                    meta.update(route=route.as_dict(), model=spare.model)
                    yield {"type": "route", **meta}
                    async for event in self.answer(spare, route, text, past[spare.name], voice):
                        if event["type"] == "token" and meta["model"] != spare.model:
                            meta["model"] = spare.model
                            yield {"type": "route", **meta}
                        content += event.get("text", "")
                        yield event
            message_id = db.add_message(conversation_id, "assistant", content, route.private, meta)
            stored = True
            yield {"type": "done", "message_id": message_id}
        except LLMError as error:
            yield {"type": "error", "message": str(error)}
            return
        finally:
            if content and not stored:
                db.add_message(conversation_id, "assistant", content, route.private, {**meta, "stopped": True})

        if settings["learn_memories"] == "true" and route.intent not in ("action", "news"):
            learner = local if local_ready else cloud if cloud_ready and not route.private and mode != "local" else None
            if learner:
                for item in await memory.learn(db, text, route.private, learner):
                    yield {"type": "memory", "memory": item}
