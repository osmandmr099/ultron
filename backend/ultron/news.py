import asyncio
import html
import json
import re
from datetime import date
from difflib import SequenceMatcher
from itertools import chain, zip_longest

import feedparser
import httpx

from .db import Database, now
from .llm import LLMError, complete_json
from .prompts import DIGEST, DIGEST_SCHEMA

HACKER_NEWS = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=20"
FEEDS = {
    "GitHub Blog": "https://github.blog/feed/",
    "InfoQ": "https://feed.infoq.com/",
    "Stack Overflow Blog": "https://stackoverflow.blog/feed/",
    "DEV Community": "https://dev.to/feed",
}


def plain(text: str, limit: int) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return " ".join(text.split())[:limit]


async def read_hacker_news(http: httpx.AsyncClient) -> list[dict]:
    response = await http.get(HACKER_NEWS)
    response.raise_for_status()
    return [
        {
            "title": plain(hit.get("title"), 200),
            "url": hit.get("url") or f"https://news.ycombinator.com/item?id={hit['objectID']}",
            "source": "Hacker News",
            "snippet": plain(hit.get("story_text"), 240),
        }
        for hit in response.json().get("hits", []) if hit.get("title")
    ]


async def read_feed(http: httpx.AsyncClient, name: str, url: str) -> list[dict]:
    response = await http.get(url)
    response.raise_for_status()
    feed = feedparser.parse(response.content)
    return [
        {"title": plain(entry.get("title"), 200), "url": entry.link, "source": name, "snippet": plain(entry.get("summary"), 240)}
        for entry in feed.entries[:6] if entry.get("title") and str(entry.get("link", "")).startswith("http")
    ]


async def collect() -> list[dict]:
    headers = {"User-Agent": "Ultron-Desktop-Assistant/0.1"}
    async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers=headers) as http:
        jobs = [read_hacker_news(http), *(read_feed(http, name, url) for name, url in FEEDS.items())]
        results = await asyncio.gather(*jobs, return_exceptions=True)
    stories, seen = [], set()
    sources = [result for result in results if not isinstance(result, BaseException)]
    for story in chain.from_iterable(zip_longest(*sources)):
        if story and story["title"].lower() not in seen:
            seen.add(story["title"].lower())
            stories.append(story)
    return stories


def similarity(first: str, second: str) -> float:
    return SequenceMatcher(None, first.lower(), second.lower()).ratio()


def find_story(item: dict, stories: list[dict]) -> int | None:
    title, number = str(item.get("title", "")), item.get("id")
    if isinstance(number, int) and 1 <= number <= len(stories) and similarity(title, stories[number - 1]["title"]) >= 0.7:
        return number
    best = max(range(len(stories)), key=lambda index: similarity(title, stories[index]["title"]))
    return best + 1 if similarity(title, stories[best]["title"]) >= 0.85 else None


def build(result: dict, stories: list[dict]) -> dict:
    items, used = [], set()
    for item in result.get("items", []):
        number = find_story(item, stories)
        if number is None or number in used:
            continue
        used.add(number)
        story = stories[number - 1]
        items.append({
            "title": story["title"], "url": story["url"], "source": story["source"],
            "category": item["category"], "summary": item["summary"], "why": item["why"],
        })
    if not items:
        raise LLMError("The model could not build a digest. Please try again.")
    return {"overview": result.get("overview", ""), "items": items[:8]}


def saved(db: Database, day: str | None = None) -> dict | None:
    row = db.one("SELECT * FROM digests WHERE day = ?", day or date.today().isoformat())
    return {**json.loads(row["content"]), "day": row["day"], "created_at": row["created_at"]} if row else None


async def generate(db: Database, clients: list) -> dict:
    stories = await collect()
    if not stories:
        raise LLMError("No news source could be reached. Check your internet connection.")
    listing = "\n".join(
        f"[{number}] {story['title']} ({story['source']})" + (f"\n    {story['snippet']}" if story["snippet"] else "")
        for number, story in enumerate(stories, 1)
    )
    messages = [{"role": "system", "content": DIGEST.render()}, {"role": "user", "content": f"Stories:\n{listing}"}]
    failure = LLMError("No model is available. Start Ollama or add a Gemini API key in Settings.")
    for client in clients:
        try:
            digest = build(await complete_json(client, messages, DIGEST_SCHEMA), stories)
        except LLMError as error:
            failure = error
            continue
        digest["model"] = client.model
        today = date.today().isoformat()
        db.run("INSERT OR REPLACE INTO digests (day, content, created_at) VALUES (?, ?, ?)", today, json.dumps(digest), now())
        return saved(db, today)
    raise failure


def as_markdown(digest: dict) -> str:
    lines = [f"### Daily digest, {digest['day']}", digest["overview"]]
    for item in digest["items"]:
        lines.append(f"**[{item['title']}]({item['url']})**  \n*{item['category']} · {item['source']}*  \n{item['summary']} {item['why']}")
    return "\n\n".join(lines)
