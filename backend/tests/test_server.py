import json

import pytest
from fastapi.testclient import TestClient

from ultron import assistant, prompts, router
from ultron.db import Database
from ultron.llm import LLMError
from ultron.server import create_app


def action_for(text):
    data = {"action": "none", "target": "", "text": "", "delay_minutes": 0, "clock_time": "", "day_offset": 0}
    if "Open" in text:
        return {**data, "action": "open_app", "target": "notepad"}
    if "note" in text:
        return {**data, "action": "create_note", "text": "ship it"}
    return {**data, "action": "set_reminder", "text": "push", "delay_minutes": 30}


class FakeClient:
    tasks: list[dict] = []

    def __init__(self, name, routing=None, available=True, broken=False):
        self.name, self.model = name, f"fake-{name}"
        self.routing = routing or {"intent": "chat", "complexity": "low", "private": False}
        self.available, self.broken, self.calls = available, broken, []

    async def ready(self):
        return self.available

    async def warm_up(self):
        pass

    async def models(self):
        return [self.model] if self.available else []

    async def stream(self, messages, schema=None, temperature=0.4):
        self.calls.append(messages)
        if schema is router.ROUTER_SCHEMA:
            yield json.dumps(self.routing)
        elif schema is prompts.TASKS_SCHEMA:
            yield json.dumps({"tasks": self.tasks})
        elif schema is prompts.ACTION_SCHEMA:
            yield json.dumps(action_for(messages[-1]["content"]))
        elif schema:
            yield '{"memories": []}'
        elif self.broken:
            raise LLMError("broken")
        else:
            yield f"hello from {self.name}"


@pytest.fixture
def api(tmp_path, monkeypatch):
    clients = {"local": FakeClient("local"), "cloud": FakeClient("cloud")}
    monkeypatch.setattr(assistant.Assistant, "clients", lambda self: (clients["local"], clients["cloud"]))
    app = create_app(Database(tmp_path / "test.db"))
    with TestClient(app, headers={"X-Ultron-Token": "test-token"}) as client:
        yield client, clients


def send(client, message, **extra):
    response = client.post("/chat", json={"message": message, **extra})
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines()]


def text_of(events):
    return "".join(event.get("text", "") for event in events)


def test_requests_without_token_are_rejected(api):
    client, _ = api
    assert client.get("/status", headers={"X-Ultron-Token": "wrong"}).status_code == 401


def test_routine_message_uses_local_model(api):
    client, clients = api
    events = send(client, "hello there")
    assert text_of(events) == "hello from local"
    assert clients["cloud"].calls == []
    assert len(client.get(f"/conversations/{events[0]['id']}").json()) == 2


def test_private_message_never_reaches_cloud_later(api):
    client, clients = api
    first = send(client, "my password is hunter2, is it strong?")
    clients["local"].routing = {"intent": "chat", "complexity": "high", "private": False}
    second = send(client, "Compare three architectures", conversation_id=first[0]["id"])
    assert text_of(second) == "hello from cloud"
    assert "hunter2" not in json.dumps(clients["cloud"].calls)


def test_private_message_does_not_fall_back_to_cloud(api):
    client, clients = api
    clients["local"].broken = True
    events = send(client, "my password is hunter2")
    assert events[-1]["type"] == "error" and clients["cloud"].calls == []


def test_cloud_failure_falls_back_to_local(api):
    client, clients = api
    clients["local"].routing = {"intent": "chat", "complexity": "high", "private": False}
    clients["cloud"].broken = True
    events = send(client, "Compare three architectures")
    assert text_of(events) == "hello from local"
    assert [e for e in events if e["type"] == "route"][-1]["route"]["reason"] == "fallback"


def test_debug_runs_analysis_before_the_fix(api):
    client, clients = api
    send(client, "for i in range(3):\n  print(j)\nNameError", intent="debug")
    answers = [call for call in clients["local"].calls if "<analysis>" in call[-1]["content"]]
    assert len(answers) == 1


def test_api_key_is_never_returned(api):
    client, _ = api
    assert client.put("/api-key", json={"key": " secret-value "}).json() == {"has_api_key": True}
    assert "secret-value" not in client.get("/settings").text
    client.put("/api-key", json={"key": ""})


def test_unknown_settings_are_ignored(api):
    client, _ = api
    saved = client.put("/settings", json={"theme": "light", "other": "x"}).json()
    assert saved["theme"] == "light" and "other" not in saved


def test_due_reminder_is_delivered_once(tmp_path, monkeypatch):
    database = Database(tmp_path / "reminders.db")
    database.run("INSERT INTO reminders (content, due_at, created_at) VALUES ('stretch', '2020-01-01T10:00:00', '')")
    database.run("INSERT INTO reminders (content, due_at, created_at) VALUES ('later', '2999-01-01T10:00:00', '')")
    monkeypatch.setattr(assistant.Assistant, "clients", lambda self: (FakeClient("local"), FakeClient("cloud")))
    with TestClient(create_app(database), headers={"X-Ultron-Token": "test-token"}) as client:
        assert [item["content"] for item in client.post("/reminders/due").json()] == ["stretch"]
        assert client.post("/reminders/due").json() == []


def test_voice_chat_uses_the_spoken_prompt(api):
    client, clients = api
    send(client, "What is a mutex?", voice=True)
    send(client, "What is a mutex?")
    prompts = [call[0]["content"] for call in clients["local"].calls if "talking with the user out loud" in call[0]["content"]]
    assert len(prompts) == 1


def test_one_message_can_hold_several_tasks(api):
    client, clients = api
    clients["local"].tasks = [
        {"kind": "action", "text": "Open notepad"}, {"kind": "action", "text": "Take a note: ship it"},
        {"kind": "action", "text": "Remind me to push in 30 minutes"}, {"kind": "question", "text": "Say hello"},
    ]
    events = send(client, "Open notepad, note that we ship it, remind me to push in 30 minutes and say hello")
    text = text_of(events)
    assert "Ready to open **Notepad**" in text and "ship it" in text and "remind you" in text and "hello from local" in text
    assert [task["state"] for task in [e for e in events if e["type"] == "tasks"][-1]["tasks"]] == ["done"] * 4
    assert len(client.get("/notes").json()) == 1 and len(client.get("/reminders").json()) == 1
    saved = client.get(f"/conversations/{events[0]['id']}").json()[-1]["meta"]
    assert [action["status"] for action in saved["actions"]] == ["pending"] and len(saved["tasks"]) == 4


def test_a_single_task_does_not_show_a_list(api):
    client, clients = api
    clients["local"].routing = {"intent": "action", "complexity": "low", "private": False}
    clients["local"].tasks = [{"kind": "action", "text": "Take a note: milk and eggs"}]
    events = send(client, "Take a note: milk and eggs")
    assert not any(event["type"] == "tasks" for event in events) and len(client.get("/notes").json()) == 1


def test_a_desktop_task_moves_to_the_local_model_when_the_cloud_fails(api, monkeypatch):
    client, clients = api
    clients["local"].routing = {"intent": "action", "complexity": "high", "private": False}
    working = FakeClient.stream

    async def stream(self, messages, schema=None, temperature=0.4):
        if self.name == "cloud":
            raise LLMError("busy")
        async for part in working(self, messages, schema, temperature):
            yield part

    monkeypatch.setattr(FakeClient, "stream", stream)
    events = send(client, "Open Notepad")
    assert [event["action"]["label"] for event in events if event["type"] == "action"] == ["Notepad"]
    assert [event["route"]["reason"] for event in events if event["type"] == "route"] == ["complex", "fallback"]
    assert events[-1]["type"] == "done"
