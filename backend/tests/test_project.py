import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ultron.db import Database
from ultron.project import checks, session, spelling, structure
from ultron.project.agent import ProjectAgent, code_from
from ultron.project.workspace import ProjectError, Workspace
from ultron.prompts import PROJECT_PLAN_SCHEMA, RECHECK_SCHEMA, REVIEW_SCHEMA
from ultron.server import create_app

PAGE = '<html>\n<head>\n<meta name="viewport" content="width=device-width">\n<link href="style.css">\n</head>\n<body>\n<a href="about.html">About</a>\n<p id="total"></p>\n<script src="app.js"></script>\n</body>\n</html>\n'
SCRIPT = "document.getElementById('totl').textContent = 1\n"
FIXED = SCRIPT.replace("totl", "total")


class ScriptedClient:
    name = model = "scripted"

    def __init__(self, plan=None, edits=None, new="<h1>About</h1>\n"):
        self.plan = plan or {"mode": "fix", "kinds": ["error"], "files": [], "instruction": "Fix it."}
        self.edits, self.new, self.messages = edits or {"app.js": [FIXED]}, new, []

    async def ready(self):
        return True

    async def stream(self, messages, schema=None, temperature=0.4):
        text = messages[-1]["content"]
        self.messages.append(text)
        if schema is REVIEW_SCHEMA:
            yield '{"findings": [], "note": "Checked."}'
        elif schema is RECHECK_SCHEMA:
            yield json.dumps({"code": "", "reason": "", "state": "done" if "Old idea" in text else "open"})
        elif schema is PROJECT_PLAN_SCHEMA:
            yield json.dumps(self.plan)
        elif "Missing file:" in text:
            yield f"```\n{self.new}```"
        elif "Problems to solve" in text:
            name = text.split("Current file: ")[1].splitlines()[0]
            versions = self.edits[name]
            yield f"```\n{versions.pop(0) if len(versions) > 1 else versions[0]}```"
        else:
            yield "It shows a total."


@pytest.fixture(autouse=True)
def private_data(tmp_path, monkeypatch):
    monkeypatch.setenv("ULTRON_DATA_DIR", str(tmp_path / "data"))


@pytest.fixture
def site(tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "index.html").write_text(PAGE, encoding="utf-8", newline="")
    (folder / "app.js").write_text(SCRIPT, encoding="utf-8", newline="")
    (folder / "style.css").write_text("p { margin: 0; }\n", encoding="utf-8", newline="")
    (folder / ".env").write_text("KEY=1", encoding="utf-8")
    (tmp_path / "outside.js").write_text("safe", encoding="utf-8")
    return folder


def collect(events):
    async def run():
        return [event async for event in events]

    return asyncio.run(run())


@pytest.mark.parametrize("name", [
    "../outside.js", "a/../../outside.js", "C:/Windows/x.js", "/x.js", "\\\\server\\share\\x.js", "app.js:hidden.js", "",
    ".env", ".git/config.js", "node_modules/x.js", "secrets.json", "tool.exe", "run.bat", "NUL.txt", "notes",
])
def test_writing_outside_the_rules_is_refused(site, name):
    before = sorted(site.parent.rglob("*"))
    with pytest.raises(ProjectError):
        Workspace(str(site)).write(name, "changed")
    assert sorted(path for path in site.parent.rglob("*") if "data" not in path.parts) == [path for path in before if "data" not in path.parts]
    assert (site.parent / "outside.js").read_text(encoding="utf-8") == "safe"


def test_linked_folders_do_not_lead_outside(site):
    target = site.parent / "private"
    target.mkdir()
    (target / "diary.txt").write_text("private", encoding="utf-8")
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(site / "link"), str(target)], capture_output=True)
    if made.returncode:
        pytest.skip("Links cannot be created here")
    workspace = Workspace(str(site))
    assert not any("diary" in name for name in workspace.files())
    with pytest.raises(ProjectError):
        workspace.write("link/diary.txt", "changed")
    assert (target / "diary.txt").read_text(encoding="utf-8") == "private"


@pytest.mark.parametrize("folder", ["C:/", "C:/Windows", "C:/Program Files/Common Files", str(Path.home()), str(Path.home().parent), str(Path.home() / "Desktop"), "C:/does/not/exist"])
def test_broad_folders_are_refused(folder):
    with pytest.raises(ProjectError):
        Workspace(folder)


def test_secret_files_are_not_listed(site):
    assert Workspace(str(site)).files() == ["index.html", "app.js", "style.css"]


def test_undo_restores_bytes_and_removes_created_files(site):
    original = b"first\r\nsecond\r\n"
    (site / "app.js").write_bytes(original)
    workspace = Workspace(str(site))
    workspace.write("app.js", "first\nchanged\n")
    workspace.write("about.html", "new")
    workspace.finish()
    assert (site / "app.js").read_bytes() == b"first\r\nchanged\r\n"
    assert Workspace(str(site)).undo() == {"restored": ["app.js", "about.html"], "kept": []}
    assert (site / "app.js").read_bytes() == original and not (site / "about.html").exists()
    with pytest.raises(ProjectError):
        workspace.undo()


def test_undo_keeps_files_that_the_user_changed_later(site):
    workspace = Workspace(str(site))
    workspace.write("app.js", "by ultron")
    workspace.finish()
    (site / "app.js").write_text("by the user", encoding="utf-8")
    assert workspace.undo() == {"restored": [], "kept": ["app.js"]}
    assert (site / "app.js").read_text(encoding="utf-8") == "by the user"


def test_checks_find_broken_links_and_ids(site):
    workspace = Workspace(str(site))
    found = checks.run(workspace, {name: workspace.read(name) for name in workspace.files()})
    assert [(item["file"], item["line"], item["kind"], item["target"]) for item in found] == [
        ("index.html", 7, "missing", "about.html"), ("app.js", 1, "error", None),
    ]


def test_agent_fixes_and_creates_files(site):
    agent = ProjectAgent(Workspace(str(site)), ScriptedClient())
    collect(agent.review())
    assert len(agent.findings) == 2
    events = collect(agent.work({"mode": "fix", "kinds": [], "files": [], "instruction": "Fix it."}))
    assert (site / "app.js").read_text(encoding="utf-8") == FIXED
    assert (site / "about.html").read_text(encoding="utf-8") == "<h1>About</h1>\n"
    assert agent.findings == [] and events[-1]["files"] == ["app.js", "about.html"]


@pytest.mark.parametrize("versions, saved", [
    ([PAGE.replace("style.css", "wrong.css")], False),
    ([PAGE.replace("style.css", "wrong.css"), PAGE.replace("About", "About us")], True),
    (["<html>\n"], False),
])
def test_edits_that_break_the_project_are_not_saved(site, versions, saved):
    agent = ProjectAgent(Workspace(str(site)), ScriptedClient(edits={"index.html": versions}))
    events = collect(agent.work({"mode": "change", "kinds": [], "files": ["index.html"], "instruction": "Rename the link."}))
    text = (site / "index.html").read_text(encoding="utf-8")
    assert ("About us" in text) is saved and "wrong.css" not in text
    assert any(event.get("state") == ("done" if saved else "failed") for event in events)


def test_project_can_be_used_through_the_service(site, monkeypatch):
    client = ScriptedClient()
    monkeypatch.setattr(session, "OllamaClient", lambda *args, **kwargs: client)
    with TestClient(create_app(Database(site.parent / "test.db")), headers={"X-Ultron-Token": "test-token"}) as api:
        assert api.get("/project").status_code == 404
        assert api.post("/project", json={"path": "C:/"}).status_code == 400
        assert api.post("/project", json={"path": str(site)}).json()["files"] == ["app.js", "index.html", "style.css"]
        assert api.get("/project/file", params={"name": "../outside.js"}).status_code == 400

        def work(message=None):
            return [json.loads(line) for line in api.post("/project/work", json={"message": message}).text.splitlines()]

        assert len(work()[-1]["findings"]) == 2
        done = work("fix the errors you found")[-1]
        assert done["can_undo"] and [item["kind"] for item in done["findings"]] == ["missing"]
        client.plan = {"mode": "fix", "kinds": ["missing"], "files": [], "instruction": "Complete it."}
        assert "made up" in "".join(event.get("text", "") for event in work("complete the missing files"))
        assert api.post("/project/undo").json()["restored"] == ["about.html"]
        client.plan = {"mode": "answer", "kinds": [], "files": [], "instruction": "Explain."}
        assert any(event.get("text") == "It shows a total." for event in work("what does it do?"))
        assert "KEY=1" not in json.dumps(client.messages)
        assert api.post("/project/undo").json()["restored"] == ["app.js"]
        assert (site / "app.js").read_text(encoding="utf-8") == SCRIPT
        assert api.put("/project/file", json={"name": "app.js", "text": "mine\n"}).status_code == 200
        assert (site / "app.js").read_text(encoding="utf-8") == "mine\n"


def test_spelling_finds_typos_and_accepts_valid_code():
    page = "<buton>x</buton>\n<my-card></my-card>\n<script>if (a <buton) {}</script>\n<!-- <dvi> -->\n<svg><path d=''/></svg>"
    style = "a:hover { colour: #12345; --brand: red; -webkit-mask: none; }\n@media (max-width: 600px) { p { margin: 0 } }\n#add { color: #fff; }"
    found = spelling.run({"a.html": page, "a.css": style})
    assert [(item["file"], item["line"], item["title"]) for item in found] == [
        ("a.html", 1, "Misspelled tag buton"), ("a.css", 1, "Misspelled property colour"), ("a.css", 1, "Invalid color #12345"),
    ]


def idea(title, line=1, name="index.html"):
    return {"file": name, "line": line, "kind": "suggestion", "title": title, "detail": "", "source": "model", "target": None}


def test_finished_suggestions_leave_the_list_and_open_ones_are_reported(site):
    agent = ProjectAgent(Workspace(str(site)), ScriptedClient(edits={"index.html": [PAGE]}))
    for item in (idea("Old idea"), idea("New idea")):
        agent.add(item)
    events = collect(agent.work({"mode": "fix", "kinds": ["suggestion"], "files": [], "instruction": "Apply."}))
    last = [event for event in events if event["type"] == "step"][-1]
    assert (last["state"], last["already"], last["open"]) == ("unchanged", ["Old idea"], ["New idea"])
    assert [item["title"] for item in agent.findings] == ["New idea"]


def test_other_findings_are_refreshed_after_an_edit(site):
    agent = ProjectAgent(Workspace(str(site)), ScriptedClient(edits={"index.html": [PAGE.replace("<body>", "<body>\n<h1>Hi</h1>")]}))
    error = {**idea("Broken", 6), "kind": "error"}
    for item in (error, idea("Old idea", 6), idea("New idea", 8)):
        agent.add(item)
    collect(agent.work({"mode": "fix", "kinds": ["error"], "files": [], "instruction": "Fix."}))
    assert [(item["title"], item["line"]) for item in agent.findings] == [("New idea", 9)]


def test_finding_ids_are_never_reused(site):
    agent = ProjectAgent(Workspace(str(site)), ScriptedClient())
    first = agent.add(idea("First"))["id"]
    agent.drop(agent.findings)
    assert agent.add(idea("Second"))["id"] != first


def test_fixes_do_not_change_prices(site):
    page = "<p data-price='70'>Coffee, 70 TL</p>\n"
    (site / "index.html").write_text(page, encoding="utf-8")
    wrong = page.replace("70 TL", "7.00 TL")
    agent = ProjectAgent(Workspace(str(site)), ScriptedClient(edits={"index.html": [wrong]}))
    agent.add(idea("Show decimals"))
    collect(agent.work({"mode": "fix", "kinds": [], "files": [], "instruction": "Fix."}))
    assert (site / "index.html").read_text(encoding="utf-8") == page
    collect(agent.work({"mode": "change", "kinds": [], "files": ["index.html"], "instruction": "Set the price to 7."}))
    assert (site / "index.html").read_text(encoding="utf-8") == wrong


@pytest.mark.parametrize(("name", "text"), [
    ("cart.js", "function clear() {\n  cart.length = 0\n  render\n"),
    ("cart.js", "const text = `total ${sum(1}`\n"),
    ("cart.js", "const text = 'open\n"),
    ("style.css", ".a {\n  color: red;\n"),
    ("index.html", "<html><body><main><p>Hi</main></body>\n"),
    ("index.html", "<div><section></div></section>"),
    ("app.py", "def go(:\n    pass\n"),
    ("data.json", '{"a": 1'),
])
def test_cut_off_or_broken_files_are_noticed(name, text):
    assert structure.problem(name, text)


@pytest.mark.parametrize(("name", "text"), [
    ("cart.js", "const a = `x ${b.map((c) => `<li>${c}</li>`).join('')} }`\nconst d = /[/)]\\(/g.test(a) // it's (\nconst e = 4 / 2 /* ( */\n"),
    ("style.css", ".a::before {\n  content: '}';\n}\n"),
    ("index.html", "<!doctype html><html><body><ul><li>One<li>Two</ul><img src='a.png'><br><script>if (1 < 2) go('<div>')</script></body></html>"),
    ("app.py", "def go():\n    pass\n"),
])
def test_valid_files_are_not_reported(name, text):
    assert structure.problem(name, text) is None


def test_a_cut_off_script_is_never_saved(site):
    (site / "app.js").write_text("function show() {\n  document.getElementById('totl').textContent = 1\n}\nshow()\n", encoding="utf-8", newline="")
    before = (site / "app.js").read_text(encoding="utf-8")
    cut = "function show() {\n  document.getElementById('total').textContent = 1\n  sho\n"
    events = collect(ProjectAgent(Workspace(site), ScriptedClient(edits={"app.js": [cut]}), findings=[idea("Wrong id", 2, "app.js")]).work({"mode": "fix", "kinds": [], "files": [], "instruction": "Fix it."}))
    assert (site / "app.js").read_text(encoding="utf-8") == before
    assert any(event.get("state") == "failed" for event in events)


def test_a_class_typo_that_moves_stays_in_the_list(site):
    page = PAGE.replace("<p id", '<p class="card"></p><p class="car"></p>\n<p id')
    (site / "index.html").write_text(page, encoding="utf-8", newline="")
    (site / "style.css").write_text(".card { color: red; }\n", encoding="utf-8", newline="")
    workspace = Workspace(site)
    known = [{**item, "id": 900} for item in checks.run(workspace, {"index.html": page, "style.css": ".card { color: red; }"}) if "Class car" in item["title"]]
    assert len(known) == 1
    moved = page.replace('class="card"', 'class="x"').replace('class="car"', 'class="card"').replace('class="x"', 'class="car"')
    client = ScriptedClient(edits={"index.html": [moved, moved]})
    agent = ProjectAgent(workspace, client, findings=known)
    collect(agent.work({"mode": "fix", "kinds": [], "files": [], "instruction": "Fix it."}))
    assert any("this problem is still there" in message for message in client.messages)
    assert [item["title"] for item in agent.findings] == ["Class car is probably card"]


@pytest.mark.parametrize(("script", "reported"), [
    ("let total = 0\nadd(button.dataset.price)\ntotal += item.price\n", True),
    ("let total = 0\nadd(Number(button.dataset.price))\ntotal += item.price\n", False),
    ("let total = 0\nadd(button.dataset.price)\ntotal += parseFloat(item.price)\n", False),
    ("label.textContent = button.dataset.price\n", False),
])
def test_text_that_is_added_as_a_number_is_found(script, reported):
    sources = {"index.html": '<button data-price="70">Tea</button>', "cart.js": script}
    assert bool(checks.text_numbers(sources)) is reported


GUIDE = "# Guide\n\n```bash\nnpm install\n```\n\nThen open the page.\n"


@pytest.mark.parametrize("answer", [f"```markdown\n{GUIDE}```", f"Here it is:\n\n```md\n{GUIDE}```\n", GUIDE])
def test_documents_with_code_blocks_are_kept_whole(answer):
    assert code_from(answer, True) == GUIDE


def test_a_cut_off_document_is_refused():
    with pytest.raises(ProjectError):
        code_from(f"```markdown\n{GUIDE}", True)


def test_a_page_that_the_user_added_is_not_overwritten(site):
    agent = ProjectAgent(Workspace(str(site)), ScriptedClient())
    collect(agent.review())
    (site / "about.html").write_text("mine", encoding="utf-8")
    plan = {"mode": "fix", "kinds": ["missing"], "files": [], "instruction": "Complete it."}
    events = collect(agent.work(plan))
    assert (site / "about.html").read_text(encoding="utf-8") == "mine"
    assert not [event for event in events if event["type"] == "change"]
    assert not [item for item in agent.findings if item["target"] == "about.html"]


def test_links_to_any_existing_file_are_accepted(site):
    (site / "my cv.pdf").write_bytes(b"%PDF")
    (site / "dist").mkdir()
    (site / "dist" / "app.js").write_text("", encoding="utf-8")
    page = '<a href="my%20cv.pdf">CV</a>\n<a href="dist/">Files</a>\n<script src="dist/app.js"></script>\n<a href="old.pdf">Old</a>\n<a href="../outside.js">Out</a>\n'
    found = checks.missing_references(Workspace(str(site)), {"index.html": page})
    assert [item["title"] for item in found] == ["old.pdf does not exist"]


def test_ids_that_a_script_adds_are_known():
    sources = {"index.html": '<p id="total"></p>', "app.js": "box.innerHTML = '<b id=\"count\"></b>'\ndocument.getElementById('count')\ndocument.getElementById('cuont')\n"}
    assert [item["line"] for item in checks.missing_ids(sources)] == [3]
