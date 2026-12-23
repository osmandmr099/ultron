import hashlib
import json
import re
from datetime import datetime
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote

from ..config import data_dir

SKIPPED = {"node_modules", "dist", "build", "out", "venv", "__pycache__", "vendor", "target"}
CODE = {".html", ".css", ".js", ".mjs", ".ts", ".jsx", ".tsx", ".json", ".py", ".md", ".txt", ".java", ".cs", ".go", ".rs", ".php", ".sql", ".vue", ".yml", ".yaml"}
VISIBLE = CODE | {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico"}
SECRET = re.compile(r"(^\.)|secret|credential|password|(^|[._-])env($|[._-])|\.(pem|key|pfx|p12)$", re.IGNORECASE)
SAFE_NAME = re.compile(r"^[^<>:\"|?*\x00-\x1f]+$")
BROAD = {"desktop", "documents", "downloads", "pictures", "music", "videos", "onedrive", "appdata"}
MAX_BYTES = 60_000
MAX_FILES = 60


class ProjectError(Exception):
    pass


def order(name: str) -> tuple:
    kinds = [".html", ".js", ".mjs", ".ts", ".jsx", ".tsx", ".py", ".css"]
    suffix = Path(name).suffix.lower()
    return (kinds.index(suffix) if suffix in kinds else len(kinds), name.count("/"), name)


class Workspace:
    def __init__(self, folder: str):
        root = Path(folder).resolve()
        if not root.is_dir():
            raise ProjectError("This folder does not exist.")
        home = Path.home().resolve()
        windows = [Path(path) for path in ("C:/Windows", "C:/Program Files", "C:/Program Files (x86)")]
        broad = root.parent == home and root.name.lower() in BROAD
        if root == Path(root.anchor) or home.is_relative_to(root) or broad or any(root.is_relative_to(path) for path in windows):
            raise ProjectError("Open a single project folder, not a drive, your home folder or a system folder.")
        self.root = root
        self.key = hashlib.sha256(str(root).lower().encode()).hexdigest()[:16]
        self.checkpoint: Path | None = None

    def locate(self, name: str, suffixes: set[str] = CODE) -> Path:
        name = name.replace("\\", "/").strip().removeprefix("./")
        parts = name.split("/")
        if not name or name.startswith("/") or not SAFE_NAME.match(name) or ".." in parts or PureWindowsPath(name).is_reserved():
            raise ProjectError(f"“{name}” is not a valid path in this project.")
        path = (self.root / name).resolve()
        if path == self.root or not path.is_relative_to(self.root):
            raise ProjectError(f"“{name}” is outside the project folder.")
        if any(part.lower() in SKIPPED or SECRET.search(part) for part in path.relative_to(self.root).parts):
            raise ProjectError(f"“{name}” is protected.")
        if path.suffix.lower() not in suffixes:
            raise ProjectError(f"“{name}” is not a supported file type.")
        return path

    def files(self, suffixes: set[str] = CODE) -> list[str]:
        found, folders = [], [self.root]
        while folders and len(found) < MAX_FILES:
            for path in sorted(folders.pop(0).iterdir()):
                if path.name.lower() in SKIPPED or SECRET.search(path.name) or path.resolve() != path:
                    continue
                if path.is_dir():
                    folders.append(path)
                elif path.suffix.lower() in suffixes and path.stat().st_size <= MAX_BYTES:
                    found.append(path.relative_to(self.root).as_posix())
        return sorted(found[:MAX_FILES], key=order)

    def read(self, name: str) -> str:
        path = self.locate(name)
        if not path.is_file():
            raise ProjectError(f"“{name}” does not exist.")
        if path.stat().st_size > MAX_BYTES:
            raise ProjectError(f"“{name}” is too large.")
        try:
            return path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
        except UnicodeDecodeError as error:
            raise ProjectError(f"“{name}” is not a UTF-8 text file.") from error

    def exists(self, name: str) -> bool:
        try:
            return self.locate(name, VISIBLE).is_file()
        except ProjectError:
            return False

    def has(self, link: str) -> bool:
        try:
            path = (self.root / unquote(link)).resolve()
            return path.is_relative_to(self.root) and path.exists()
        except (OSError, ValueError):
            return False

    def write(self, name: str, text: str) -> None:
        path = self.locate(name)
        if len(text.encode()) > MAX_BYTES:
            raise ProjectError(f"“{name}” would become too large.")
        old = path.read_bytes() if path.is_file() else None
        self.remember(name, old)
        if old and b"\r\n" in old:
            text = text.replace("\n", "\r\n")
        data = text.encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{path.name}.ultron-tmp")
        partial.write_bytes(data)
        partial.replace(path)
        self.record(name, hashlib.sha256(data).hexdigest())

    def backups(self) -> Path:
        return data_dir() / "backups" / self.key

    def begin(self) -> None:
        self.checkpoint = self.backups() / datetime.now().strftime("%Y%m%d-%H%M%S-%f")

    def manifest(self) -> dict:
        path = self.checkpoint / "manifest.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def save_manifest(self, content: dict) -> None:
        self.checkpoint.mkdir(parents=True, exist_ok=True)
        (self.checkpoint / "manifest.json").write_text(json.dumps(content), encoding="utf-8")

    def remember(self, name: str, old: bytes | None) -> None:
        if self.checkpoint is None:
            self.begin()
        content = self.manifest()
        if name in content:
            return
        content[name] = {"backup": None, "after": None}
        self.checkpoint.mkdir(parents=True, exist_ok=True)
        if old is not None:
            content[name]["backup"] = f"{len(content)}.bak"
            (self.checkpoint / content[name]["backup"]).write_bytes(old)
        self.save_manifest(content)

    def record(self, name: str, digest: str) -> None:
        content = self.manifest()
        content[name]["after"] = digest
        self.save_manifest(content)

    def finish(self) -> str | None:
        name = self.checkpoint.name if self.checkpoint and self.checkpoint.exists() else None
        self.checkpoint = None
        return name

    def undo(self) -> dict:
        saved = sorted(self.backups().glob("*/manifest.json")) if self.backups().exists() else []
        if not saved:
            raise ProjectError("There is nothing to undo.")
        folder = saved[-1].parent
        restored, kept = [], []
        for name, entry in json.loads(saved[-1].read_text(encoding="utf-8")).items():
            path = self.locate(name)
            current = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            if current != entry["after"]:
                kept.append(name)
                continue
            if entry["backup"]:
                path.write_bytes((folder / entry["backup"]).read_bytes())
            else:
                path.unlink()
            restored.append(name)
        saved[-1].rename(folder / "undone.json")
        return {"restored": restored, "kept": kept}

    def can_undo(self) -> bool:
        return self.backups().exists() and any(self.backups().glob("*/manifest.json"))
