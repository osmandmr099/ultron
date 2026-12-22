import asyncio
import re
from dataclasses import asdict, dataclass

from .llm import LLMError, complete_json
from .prompts import ROUTER, ROUTER_SCHEMA

SECRET_PATTERN = re.compile(
    r"(sk-[\w-]{16,}|AIza[\w-]{20,}|gh[pousr]_\w{20,}|AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b(?:password|passwd|api[ _-]?key|secret|token)\b\s*(?:is\b|=|:)\s*\S+)",
    re.IGNORECASE,
)
PRIVATE_PATTERN = re.compile(
    r"\b(confidential|do not share|don't share|keep (?:this|it) (?:private|local)|my (?:password|salary|bank|credit card|diagnosis|passport))\b",
    re.IGNORECASE,
)
KEYWORDS = [
    ("action", r"^\s*(?:please\s+)?(?:open|launch|start|remind me|note that|take a note|save a note|set a reminder)\b"),
    ("news", r"\b(?:news|headlines|daily digest|daily report)\b"),
    ("debug", r"\b(?:traceback|exception|\w*error|bug|not working|crash\w*|fails?)\b"),
    ("generate", r"\b(?:write|create|implement|generate|build)\b.*\b(?:function|class|script|code|program|api|component|query|test)\b"),
    ("explain", r"\b(?:explain|what is|what does|how does|how do i|difference between)\b"),
]

CLASSIFY_SECONDS = 30


@dataclass
class Route:
    target: str
    intent: str
    complexity: str
    private: bool
    reason: str

    def as_dict(self) -> dict:
        return asdict(self)


def has_secret(text: str) -> bool:
    return bool(SECRET_PATTERN.search(text))


def looks_private(text: str) -> bool:
    return has_secret(text) or bool(PRIVATE_PATTERN.search(text))


def classify_by_keywords(text: str) -> dict:
    intent = next((name for name, pattern in KEYWORDS if re.search(pattern, text, re.IGNORECASE)), "chat")
    return {"intent": intent, "complexity": "high" if len(text) > 1500 else "low", "private": False}


async def classify(text: str, local, local_ready: bool) -> dict:
    if not local_ready:
        return classify_by_keywords(text)
    messages = [{"role": "system", "content": ROUTER.render()}, {"role": "user", "content": f"Input: {text[:4000]}"}]
    try:
        return await asyncio.wait_for(complete_json(local, messages, ROUTER_SCHEMA), CLASSIFY_SECONDS)
    except (LLMError, TimeoutError):
        return classify_by_keywords(text)


def choose_target(result: dict, mode: str, local_ready: bool, cloud_ready: bool) -> tuple[str, str]:
    if mode in ("local", "cloud"):
        return mode, "manual"
    if result["private"]:
        return "local", "private"
    if not local_ready and cloud_ready:
        return "cloud", "local_unavailable"
    if result["complexity"] == "high":
        return ("cloud", "complex") if cloud_ready else ("local", "cloud_unavailable")
    return "local", "routine"


async def decide(text: str, mode: str, forced_intent: str | None, local, local_ready: bool, cloud_ready: bool) -> Route:
    result = await classify(text, local, local_ready)
    result["private"] = bool(result["private"]) or looks_private(text)
    target, reason = choose_target(result, mode, local_ready, cloud_ready)
    return Route(target, forced_intent or result["intent"], result["complexity"], result["private"], reason)
