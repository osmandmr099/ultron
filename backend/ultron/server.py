import asyncio
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__, actions, memory, news, speech, spoken, voice
from .assistant import Assistant
from .config import data_dir, read_api_key, write_api_key
from .db import Database, now
from .llm import LLMError, complete
from .project.session import ProjectSession, safely
from .project.workspace import ProjectError
from .prompts import PROMPT_VERSIONS

TOKEN = os.environ.get("ULTRON_TOKEN", "")
MAX_AUDIO = 25 * 1024 * 1024


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: int | None = None
    mode: Literal["auto", "local", "cloud"] = "auto"
    intent: Literal["debug", "generate", "explain"] | None = None
    voice: bool = False


class MemoryRequest(BaseModel):
    content: str = Field(min_length=1, max_length=300)


class ActionRequest(BaseModel):
    approved: bool


class LabRequest(BaseModel):
    task: Literal["router", "action"]
    message: str = Field(min_length=1, max_length=2000)
    target: Literal["local", "cloud"] = "local"


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class SentenceRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    voice: str | None = None


class FolderRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class ProjectRequest(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=4000)
    target: Literal["local", "cloud"] = "local"


class FileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=400)
    text: str = Field(max_length=60000)


class KeyRequest(BaseModel):
    key: str = Field(max_length=200)


def check_token(x_ultron_token: str = Header(default="")) -> None:
    if not TOKEN or not secrets.compare_digest(x_ultron_token.encode(), TOKEN.encode()):
        raise HTTPException(401, "Invalid token")


def create_app(db: Database | None = None) -> FastAPI:
    db = db or Database(data_dir() / "ultron.db")
    assistant = Assistant(db)
    digest_lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        warming = asyncio.create_task(assistant.clients()[0].warm_up())
        listening = asyncio.create_task(asyncio.to_thread(speech.warm_up, db.settings()["dictation_model"]))
        speaking = asyncio.create_task(asyncio.to_thread(voice.warm_up))
        yield
        for task in (warming, listening, speaking):
            task.cancel()
        db.close()

    app = FastAPI(title="Ultron", version=__version__, lifespan=lifespan, dependencies=[Depends(check_token)], docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.get("/status")
    async def status():
        local, cloud = assistant.clients()
        models = await local.models()
        return {
            "version": __version__, "local_ready": local.model in models, "local_models": models,
            "local_model": local.model, "cloud_ready": await cloud.ready(), "cloud_model": cloud.model,
        }

    @app.post("/chat")
    async def chat(request: ChatRequest):
        if request.conversation_id and not db.one("SELECT id FROM conversations WHERE id = ?", request.conversation_id):
            raise HTTPException(404, "Conversation not found")

        async def events():
            async for event in assistant.reply(request.message.strip(), request.conversation_id, request.mode, request.intent, request.voice):
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(events(), media_type="application/x-ndjson")

    @app.get("/conversations")
    def conversations():
        return db.query("SELECT * FROM conversations ORDER BY updated_at DESC, id DESC")

    @app.get("/conversations/{conversation_id}")
    def conversation(conversation_id: int):
        rows = db.messages(conversation_id)
        for row in rows:
            old = row["meta"].pop("action", None)
            if old:
                row["meta"]["actions"] = [old]
            for action in row["meta"].get("actions", []):
                current = db.one("SELECT status FROM actions WHERE id = ?", action["id"])
                action["status"] = current["status"] if current else "cancelled"
        return rows

    @app.delete("/conversations/{conversation_id}")
    def delete_conversation(conversation_id: int):
        return {"deleted": db.run("DELETE FROM conversations WHERE id = ?", conversation_id)}

    @app.post("/actions/{action_id}")
    def resolve_action(action_id: int, request: ActionRequest):
        action = actions.resolve(db, action_id, request.approved)
        if not action:
            raise HTTPException(404, "Action not found")
        return action

    @app.get("/memories")
    def memories():
        return db.query("SELECT * FROM memories ORDER BY id DESC")

    @app.post("/memories")
    def add_memory(request: MemoryRequest):
        saved = memory.add(db, request.content, "preference")
        if not saved:
            raise HTTPException(400, "This memory already exists or contains a credential.")
        return saved

    @app.delete("/memories/{memory_id}")
    def delete_memory(memory_id: int):
        return {"deleted": db.run("DELETE FROM memories WHERE id = ?", memory_id)}

    @app.get("/notes")
    def notes():
        return db.query("SELECT * FROM notes ORDER BY id DESC")

    @app.delete("/notes/{note_id}")
    def delete_note(note_id: int):
        return {"deleted": db.run("DELETE FROM notes WHERE id = ?", note_id)}

    @app.get("/reminders")
    def reminders():
        return db.query("SELECT * FROM reminders ORDER BY delivered, due_at")

    @app.post("/reminders/due")
    def due_reminders():
        rows = db.query("SELECT * FROM reminders WHERE delivered = 0 AND due_at <= ?", now())
        for row in rows:
            db.run("UPDATE reminders SET delivered = 1 WHERE id = ?", row["id"])
        return rows

    @app.delete("/reminders/{reminder_id}")
    def delete_reminder(reminder_id: int):
        return {"deleted": db.run("DELETE FROM reminders WHERE id = ?", reminder_id)}

    @app.get("/digest")
    def digest():
        return news.saved(db)

    @app.post("/digest")
    async def create_digest(refresh: bool = False):
        async with digest_lock:
            existing = news.saved(db)
            if existing and not refresh:
                return existing
            local, cloud = assistant.clients()
            clients = [client for client in (cloud, local) if await client.ready()]
            try:
                return await news.generate(db, clients)
            except LLMError as error:
                raise HTTPException(502, str(error)) from error

    @app.get("/lab/prompts")
    def lab_prompts():
        return PROMPT_VERSIONS

    @app.post("/lab")
    async def lab(request: LabRequest):
        client = assistant.clients()[0 if request.target == "local" else 1]
        results = {}
        try:
            for version, prompt in PROMPT_VERSIONS[request.task].items():
                started = time.perf_counter()
                output = await complete(client, [
                    {"role": "system", "content": prompt}, {"role": "user", "content": f"Input: {request.message}"},
                ])
                results[version] = {"output": output, "seconds": round(time.perf_counter() - started, 2)}
        except LLMError as error:
            raise HTTPException(502, str(error)) from error
        return results

    @app.post("/transcribe")
    async def transcribe(audio: UploadFile):
        data = await audio.read(MAX_AUDIO + 1)
        if len(data) > MAX_AUDIO:
            raise HTTPException(413, "The recording is too long.")
        try:
            return {"text": await asyncio.to_thread(speech.transcribe, data, db.settings()["dictation_model"])}
        except Exception as error:
            raise HTTPException(500, "The recording could not be transcribed.") from error

    @app.get("/speech/status")
    def speech_status():
        return voice.status()

    @app.post("/speech/text")
    async def speech_text(request: SpeechRequest):
        local, _ = assistant.clients()
        text = await spoken.prepare(request.text, local if await local.ready() else None)
        return {"sentences": voice.sentences(text)}

    @app.post("/speech/audio")
    async def speech_audio(request: SentenceRequest):
        try:
            audio = await asyncio.to_thread(voice.speak, request.text, request.voice or db.settings()["voice"])
        except Exception as error:
            raise HTTPException(500, "The English voice could not be prepared.") from error
        return Response(audio, media_type="audio/wav")

    projects: dict[str, ProjectSession] = {}

    def open_project() -> ProjectSession:
        if "open" not in projects:
            raise HTTPException(404, "No project is open.")
        return projects["open"]

    def idle_project() -> ProjectSession:
        project = open_project()
        if project.lock.locked():
            raise HTTPException(409, "Ultron is still working on this project.")
        return project

    @app.exception_handler(ProjectError)
    async def project_problem(_, error: ProjectError):
        return JSONResponse({"detail": str(error)}, 400)

    @app.post("/project")
    async def choose_project(request: FolderRequest):
        project = projects.get("open")
        if project and project.lock.locked():
            raise HTTPException(409, "Ultron is still working on the open project.")
        projects["open"] = ProjectSession(request.path, db)
        return projects["open"].describe()

    @app.get("/project")
    async def current_project():
        return open_project().describe()

    @app.get("/project/file")
    async def project_file(name: str):
        return {"text": open_project().workspace.read(name)}

    @app.put("/project/file")
    async def save_project_file(request: FileRequest):
        project = idle_project()
        project.workspace.begin()
        try:
            project.workspace.write(request.name, request.text)
        finally:
            project.workspace.finish()
        return project.describe()

    @app.post("/project/work")
    async def project_work(request: ProjectRequest):
        project = idle_project()

        async def events():
            work = project.chat(request.message.strip(), request.target) if request.message else project.review(request.target)
            async for event in safely(project, work):
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(events(), media_type="application/x-ndjson")

    @app.delete("/project/findings/{finding_id}")
    async def dismiss_finding(finding_id: int):
        return idle_project().dismiss(finding_id)

    @app.post("/project/undo")
    async def undo_project():
        return idle_project().undo()

    @app.get("/settings")
    def settings():
        return {**db.settings(), "has_api_key": bool(read_api_key())}

    @app.put("/settings")
    def save_settings(values: dict[str, str]):
        db.save_settings(values)
        return {**db.settings(), "has_api_key": bool(read_api_key())}

    @app.put("/api-key")
    def save_key(request: KeyRequest):
        write_api_key(request.key)
        return {"has_api_key": bool(read_api_key())}

    return app
