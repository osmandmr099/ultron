import re
import sqlite3

from .db import Database, now
from .llm import LLMError, complete_json
from .prompts import MEMORY, MEMORY_SCHEMA
from .router import has_secret

PERSONAL_PATTERN = re.compile(r"\b(i|i'm|i've|my|mine|me|remember|we|our)\b", re.IGNORECASE)
MAX_IN_PROMPT = 25


def add(db: Database, content: str, category: str, private: bool = False) -> dict | None:
    content = " ".join(content.split())[:300]
    if not content or has_secret(content):
        return None
    if db.one("SELECT id FROM memories WHERE lower(content) = lower(?)", content):
        return None
    try:
        memory_id = db.run(
            "INSERT INTO memories (content, category, private, created_at) VALUES (?, ?, ?, ?)",
            content, category, int(private), now(),
        )
    except sqlite3.IntegrityError:
        return None
    return db.one("SELECT * FROM memories WHERE id = ?", memory_id)


def as_context(db: Database, for_cloud: bool) -> str:
    where = "WHERE private = 0" if for_cloud else ""
    lasting = db.query(f"SELECT content FROM memories {where} {'AND' if where else 'WHERE'} category != 'task' ORDER BY id DESC LIMIT ?", MAX_IN_PROMPT)
    tasks = db.query(f"SELECT content FROM memories {where} {'AND' if where else 'WHERE'} category = 'task' ORDER BY id DESC LIMIT 5")
    parts = []
    if lasting:
        parts.append("Saved memories about the user:\n" + "\n".join(f"- {row['content']}" for row in lasting))
    if tasks:
        parts.append("Recent tasks you completed for the user:\n" + "\n".join(f"- {row['content']}" for row in tasks))
    return "\n\n".join(parts)


async def learn(db: Database, text: str, private: bool, client) -> list[dict]:
    if not PERSONAL_PATTERN.search(text) or has_secret(text):
        return []
    messages = [{"role": "system", "content": MEMORY.render()}, {"role": "user", "content": f"Input: {text[:3000]}"}]
    try:
        result = await complete_json(client, messages, MEMORY_SCHEMA)
    except LLMError:
        return []
    saved = [add(db, item["content"], item["category"], private) for item in result.get("memories", [])[:4]]
    return [item for item in saved if item]
