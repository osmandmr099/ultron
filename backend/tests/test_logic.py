import json
from datetime import datetime

import pytest

from ultron import actions, memory, news
from ultron.router import choose_target, classify_by_keywords, looks_private

NOW = datetime(2026, 12, 22, 14, 0)


@pytest.mark.parametrize("text", [
    "my password is hunter2", "API_KEY=abc123", "This is confidential", "use sk-abcdefghijklmnop1234",
])
def test_private_text_is_detected(text):
    assert looks_private(text)


@pytest.mark.parametrize("text", ["How do password managers work?", "Explain token buckets", "What is a secret sharing scheme?"])
def test_normal_text_is_not_private(text):
    assert not looks_private(text)


@pytest.mark.parametrize("private,complexity,mode,local,cloud,expected", [
    (True, "high", "auto", True, True, "local"),
    (True, "high", "auto", False, True, "local"),
    (False, "high", "auto", True, True, "cloud"),
    (False, "high", "auto", True, False, "local"),
    (False, "low", "auto", True, True, "local"),
    (False, "low", "auto", False, True, "cloud"),
    (False, "low", "cloud", True, True, "cloud"),
])
def test_routing(private, complexity, mode, local, cloud, expected):
    assert choose_target({"private": private, "complexity": complexity}, mode, local, cloud)[0] == expected


@pytest.mark.parametrize("text,intent", [
    ("Open notepad", "action"), ("Show me the tech news", "news"), ("I get a TypeError", "debug"),
    ("Write a function that sorts", "generate"), ("Explain closures", "explain"), ("Thanks a lot", "chat"),
])
def test_keyword_fallback(text, intent):
    assert classify_by_keywords(text)["intent"] == intent


@pytest.mark.parametrize("data,expected", [
    ({"delay_minutes": 20}, datetime(2026, 12, 22, 14, 20)),
    ({"clock_time": "15:00", "day_offset": 1}, datetime(2026, 12, 23, 15, 0)),
    ({"clock_time": "09:00", "day_offset": 0}, datetime(2026, 12, 23, 9, 0)),
    ({"clock_time": "25:99"}, None),
    ({"delay_minutes": 0}, None),
])
def test_reminder_time(data, expected):
    assert actions.reminder_time(data, NOW) == expected


@pytest.mark.parametrize("target,expected", [
    ("github.com", "https://github.com"), ("http://example.org/a", "http://example.org/a"),
    ("file:///C:/Windows", None), ("javascript:alert(1)", None), ("not a site", None), ("C:\\Windows\\cmd.exe", None),
])
def test_only_web_addresses_are_accepted(target, expected):
    assert actions.clean_url(target) == expected


def test_unknown_apps_are_refused(db):
    text, action = actions.handle(db, {"action": "open_app", "target": "powershell -c del"}, False)
    assert action is None and "can't open" in text


def test_apps_open_only_after_approval(db, monkeypatch):
    launched = []
    monkeypatch.setattr(actions, "launch", lambda kind, target: launched.append(target))
    _, action = actions.handle(db, {"action": "open_app", "target": "Notepad"}, False)
    assert launched == []
    assert actions.resolve(db, action["id"], True)["status"] == "done"
    actions.resolve(db, action["id"], True)
    assert launched == ["notepad.exe"]


def test_cancelled_action_never_runs(db, monkeypatch):
    launched = []
    monkeypatch.setattr(actions, "launch", lambda kind, target: launched.append(target))
    _, action = actions.handle(db, {"action": "open_website", "target": "github.com"}, False)
    assert actions.resolve(db, action["id"], False)["status"] == "cancelled"
    actions.resolve(db, action["id"], True)
    assert launched == []


def test_memory_skips_duplicates_and_credentials(db):
    assert memory.add(db, "The user likes Rust.", "preference")
    assert memory.add(db, "the user likes rust.", "preference") is None
    assert memory.add(db, "password: hunter2", "fact") is None


def test_private_memories_stay_out_of_cloud_context(db):
    memory.add(db, "The user likes Rust.", "preference")
    memory.add(db, "The user earns 45k.", "fact", private=True)
    assert "45k" in memory.as_context(db, for_cloud=False)
    assert "45k" not in memory.as_context(db, for_cloud=True)
    assert "Rust" in memory.as_context(db, for_cloud=True)


def test_digest_matches_stories_by_title():
    stories = [
        {"title": "Git 3.0 released", "url": "https://git.dev", "source": "Test", "snippet": ""},
        {"title": "Critical bug fixed in OpenSSL", "url": "https://ssl.dev", "source": "Test", "snippet": ""},
    ]
    text = {"category": "Tools", "summary": "s", "why": "w"}
    digest = news.build({"overview": "o", "items": [
        {"id": 1, "title": "Critical bug fixed in OpenSSL", **text},
        {"id": 1, "title": "Git 3.0 released", **text},
        {"id": 1, "title": "Git 3.0 released", **text},
        {"id": 2, "title": "A story that does not exist", **text},
        {"id": 9, "title": "", **text},
    ]}, stories)
    assert [entry["url"] for entry in digest["items"]] == ["https://ssl.dev", "https://git.dev"]


def test_message_metadata_round_trip(db):
    conversation = db.create_conversation("hello " * 30)
    db.add_message(conversation, "assistant", "hi", True, {"model": "m"})
    row = db.messages(conversation)[0]
    assert row["private"] is True and row["meta"] == {"model": "m"}
    assert len(db.query("SELECT title FROM conversations")[0]["title"]) <= 48
    json.dumps(row)
