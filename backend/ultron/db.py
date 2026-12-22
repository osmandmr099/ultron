import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .config import DEFAULT_SETTINGS

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL, content TEXT NOT NULL, private INTEGER NOT NULL DEFAULT 0,
    meta TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY, content TEXT NOT NULL UNIQUE, category TEXT NOT NULL,
    private INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY, content TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY, content TEXT NOT NULL, due_at TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL,
    label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS digests (
    day TEXT PRIMARY KEY, content TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path | str):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def query(self, sql: str, *args) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._conn.execute(sql, args).fetchall()]

    def one(self, sql: str, *args) -> dict | None:
        rows = self.query(sql, *args)
        return rows[0] if rows else None

    def run(self, sql: str, *args) -> int:
        with self._lock, self._conn:
            cursor = self._conn.execute(sql, args)
            return cursor.lastrowid if sql.lstrip().upper().startswith("INSERT") else cursor.rowcount

    def settings(self) -> dict[str, str]:
        stored = {row["key"]: row["value"] for row in self.query("SELECT key, value FROM settings")}
        return {**DEFAULT_SETTINGS, **stored}

    def save_settings(self, values: dict[str, str]) -> None:
        for key, value in values.items():
            if key in DEFAULT_SETTINGS:
                self.run("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", key, value)

    def create_conversation(self, first_message: str) -> int:
        title = " ".join(first_message.split())
        title = title if len(title) <= 48 else title[:47].rstrip() + "…"
        return self.run("INSERT INTO conversations (title, updated_at) VALUES (?, ?)", title, now())

    def add_message(self, conversation_id: int, role: str, content: str, private: bool, meta: dict | None = None) -> int:
        message_id = self.run(
            "INSERT INTO messages (conversation_id, role, content, private, meta, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            conversation_id, role, content, int(private), json.dumps(meta or {}), now(),
        )
        self.run("UPDATE conversations SET updated_at = ? WHERE id = ?", now(), conversation_id)
        return message_id

    def messages(self, conversation_id: int) -> list[dict]:
        rows = self.query("SELECT * FROM messages WHERE conversation_id = ? ORDER BY id", conversation_id)
        for row in rows:
            row["meta"] = json.loads(row["meta"])
            row["private"] = bool(row["private"])
        return rows
