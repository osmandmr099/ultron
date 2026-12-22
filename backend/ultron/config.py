import os
from pathlib import Path

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
CLOUD_BACKUPS = ["gemini-3.5-flash", "gemini-3.1-flash-lite"]

DEFAULT_SETTINGS = {
    "language": "en",
    "theme": "dark",
    "local_model": "qwen3:8b",
    "cloud_model": "gemini-3.8-flash",
    "speak_replies": "false",
    "voice": "af_heart",
    "dictation_model": "base.en",
    "auto_digest": "true",
    "learn_memories": "true",
    "keep_in_tray": "true",
    "voice_shortcut": "Alt+Space",
}


def data_dir() -> Path:
    custom = os.environ.get("ULTRON_DATA_DIR")
    base = Path(custom) if custom else Path(os.environ.get("APPDATA", Path.home())) / "Ultron" / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base


def read_api_key() -> str:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    env_file = data_dir() / ".env"
    if not env_file.exists():
        return ""
    for line in env_file.read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "GEMINI_API_KEY":
            return value.strip().strip("\"'")
    return ""


def write_api_key(key: str) -> None:
    cleaned = "".join(key.split())
    (data_dir() / ".env").write_text(f"GEMINI_API_KEY={cleaned}\n", encoding="utf-8")
