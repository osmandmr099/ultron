import hashlib
import io
import re
import threading
import wave

import httpx

from .config import data_dir

SOURCE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
FILES = {
    "kokoro-v1.0.fp16.onnx": (163527961, "f3a290d384fbb27966d462905c71a46cef9e5fd00516b40df32a0b4afe77ac96"),
    "voices-v1.0.bin": (28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}
VOICES = ["af_heart", "am_michael", "bf_emma", "bm_george"]

_engine = None
_lock = threading.Lock()
_downloaded = 0


def folder():
    path = data_dir() / "voice"
    path.mkdir(exist_ok=True)
    return path


def installed() -> bool:
    return all((folder() / name).exists() and (folder() / name).stat().st_size == size for name, (size, _) in FILES.items())


def status() -> dict:
    total = sum(size for size, _ in FILES.values())
    ready = installed()
    return {"ready": ready, "percent": 100 if ready else min(99, int(_downloaded * 100 / total))}


def download() -> None:
    global _downloaded
    _downloaded = 0
    for name, (size, checksum) in FILES.items():
        target = folder() / name
        if target.exists() and target.stat().st_size == size:
            _downloaded += size
            continue
        partial = target.with_suffix(".part")
        digest = hashlib.sha256()
        with httpx.stream("GET", f"{SOURCE}/{name}", follow_redirects=True, timeout=30) as response, partial.open("wb") as file:
            response.raise_for_status()
            for block in response.iter_bytes(262144):
                file.write(block)
                digest.update(block)
                _downloaded += len(block)
        if digest.hexdigest() != checksum:
            partial.unlink()
            raise ValueError("The voice download is damaged.")
        partial.replace(target)


def load() -> None:
    global _engine
    import onnxruntime
    from kokoro_onnx import Kokoro

    if _engine is None:
        onnxruntime.set_default_logger_severity(3)
        model, voices = (str(folder() / name) for name in FILES)
        _engine = Kokoro(model, voices)
        _engine.create("Ready.", voice=VOICES[0], lang="en-us")


def warm_up() -> None:
    with _lock:
        if installed():
            load()


def speak(text: str, voice: str) -> bytes:
    import numpy

    voice = voice if voice in VOICES else VOICES[0]
    with _lock:
        if not installed():
            download()
        load()
        samples, rate = _engine.create(text, voice=voice, lang="en-gb" if voice.startswith("b") else "en-us")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((numpy.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [part for part in parts if re.search(r"\w", part)]
