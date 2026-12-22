import io
import os
import threading

from .config import data_dir

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

MODELS = ["base.en", "small.en"]
KEYWORDS = "Ultron, Python, TypeScript, JavaScript, React, API, JSON, async, git, GitHub, VS Code, Docker, SQL"

_models: dict = {}
_lock = threading.Lock()


def load(name: str, only_installed: bool = False):
    from faster_whisper import WhisperModel

    name = name if name in MODELS else MODELS[0]
    if name not in _models:
        _models[name] = WhisperModel(
            name, device="cpu", compute_type="int8",
            download_root=str(data_dir() / "speech"), local_files_only=only_installed,
        )
    return _models[name]


def warm_up(name: str) -> None:
    with _lock:
        try:
            load(name, only_installed=True)
        except Exception:
            _models.clear()


def transcribe(audio: bytes, name: str) -> str:
    with _lock:
        segments, _ = load(name).transcribe(
            io.BytesIO(audio), language="en", vad_filter=True, hotwords=KEYWORDS, condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
