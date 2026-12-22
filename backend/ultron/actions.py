import os
import re
import subprocess
import webbrowser
from datetime import datetime, timedelta

from . import memory
from .db import Database, now
from .llm import complete_json
from .prompts import ACTION, ACTION_SCHEMA, TASKS, TASKS_SCHEMA

APPS = {
    "notepad": ("Notepad", "notepad.exe"),
    "calculator": ("Calculator", "calc.exe"),
    "paint": ("Paint", "mspaint.exe"),
    "file explorer": ("File Explorer", "explorer.exe"),
    "task manager": ("Task Manager", "taskmgr.exe"),
    "terminal": ("Windows Terminal", "wt.exe"),
    "visual studio code": ("Visual Studio Code", "vscode:"),
    "spotify": ("Spotify", "spotify:"),
    "settings": ("Windows Settings", "ms-settings:"),
}
ALIASES = {
    "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
    "calc": "calculator", "explorer": "file explorer", "files": "file explorer",
    "windows terminal": "terminal", "ms paint": "paint", "windows settings": "settings",
}
WEBSITE_PATTERN = re.compile(r"^(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})(?::\d{1,5})?(/[^\s]*)?$", re.IGNORECASE)


SEVERAL = re.compile(r"\b(?:and|then|also|after that|plus)\b|[,;\n]", re.IGNORECASE)
STARTS_ACTION = re.compile(r"\b(?:open|launch|start|remind me|reminder|note)\b", re.IGNORECASE)


def find_app(name: str) -> tuple[str, str] | None:
    key = re.sub(r"\s+(app|application)$", "", name.strip().lower())
    return APPS.get(ALIASES.get(key, key))


def clean_url(target: str) -> str | None:
    target = target.strip()
    if not WEBSITE_PATTERN.match(target):
        return None
    return target if target.lower().startswith(("http://", "https://")) else f"https://{target}"


def reminder_time(data: dict, current: datetime) -> datetime | None:
    clock = str(data.get("clock_time", "")).strip()
    if clock:
        try:
            parsed = datetime.strptime(clock, "%H:%M")
        except ValueError:
            return None
        offset = max(0, min(int(data.get("day_offset", 0)), 365))
        due = current.replace(hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0) + timedelta(days=offset)
        return due if due > current else due + timedelta(days=1)
    delay = int(data.get("delay_minutes", 0))
    return current + timedelta(minutes=delay) if 0 < delay <= 525600 else None


def propose(db: Database, kind: str, target: str, label: str) -> dict:
    action_id = db.run("INSERT INTO actions (kind, target, label, created_at) VALUES (?, ?, ?, ?)", kind, target, label, now())
    return {"id": action_id, "kind": kind, "label": label, "target": target, "status": "pending"}


def handle(db: Database, data: dict, private: bool) -> tuple[str, dict | None]:
    kind = data.get("action")
    text = str(data.get("text", "")).strip()
    target = str(data.get("target", "")).strip()

    if kind == "open_app":
        app = find_app(target)
        if app:
            return f"Ready to open **{app[0]}**. Please confirm.", propose(db, kind, app[1], app[0])
        names = ", ".join(sorted(name for name, _ in APPS.values()))
        return f"I can't open “{target}” yet. Apps I can open: {names}.", None

    if kind == "open_website":
        url = clean_url(target)
        if url:
            return f"Ready to open **{url}**. Please confirm.", propose(db, kind, url, url)
        return "I couldn't find a valid web address in that request.", None

    if kind == "create_note" and text:
        db.run("INSERT INTO notes (content, created_at) VALUES (?, ?)", text, now())
        memory.add(db, f"Saved a note: {text[:120]}", "task", private)
        return f"Saved to your notes: “{text}”", None

    if kind == "set_reminder" and text:
        due = reminder_time(data, datetime.now())
        if not due:
            return "When should I remind you? For example: “in 20 minutes” or “tomorrow at 15:00”.", None
        db.run("INSERT INTO reminders (content, due_at, created_at) VALUES (?, ?, ?)", text, due.isoformat(timespec="seconds"), now())
        memory.add(db, f"Set a reminder for {due:%d %b %Y %H:%M}: {text[:120]}", "task", private)
        return f"I'll remind you on **{due:%A, %d %B at %H:%M}**: {text}", None

    return "I can't do that. I can open apps and websites, save notes and set reminders.", None


def may_have_several(text: str) -> bool:
    return len(text) < 1000 and bool(SEVERAL.search(text)) and bool(STARTS_ACTION.search(text))


async def split(text: str, client) -> list[dict]:
    messages = [{"role": "system", "content": TASKS.render()}, {"role": "user", "content": f"Input: {text}"}]
    tasks = (await complete_json(client, messages, TASKS_SCHEMA))["tasks"]
    return [task for task in tasks if task["text"].strip()]


async def interpret(db: Database, text: str, client, private: bool) -> tuple[str, dict | None]:
    messages = [{"role": "system", "content": ACTION.render()}, {"role": "user", "content": f"Input: {text[:2000]}"}]
    data = await complete_json(client, messages, ACTION_SCHEMA)
    return handle(db, data, private)


def launch(kind: str, target: str) -> None:
    if kind == "open_website":
        webbrowser.open(target)
    elif target.endswith(".exe"):
        subprocess.Popen([target], close_fds=True)
    else:
        os.startfile(target)


def resolve(db: Database, action_id: int, approved: bool) -> dict | None:
    changed = db.run(
        "UPDATE actions SET status = ? WHERE id = ? AND status = 'pending'",
        "running" if approved else "cancelled", action_id,
    )
    action = db.one("SELECT * FROM actions WHERE id = ?", action_id)
    if not action or not changed or not approved:
        return action
    try:
        launch(action["kind"], action["target"])
        status = "done"
        memory.add(db, f"Opened {action['label']} on {datetime.now():%d %b %Y}.", "task")
    except OSError:
        status = "failed"
    db.run("UPDATE actions SET status = ? WHERE id = ?", status, action_id)
    return {**action, "status": status}
