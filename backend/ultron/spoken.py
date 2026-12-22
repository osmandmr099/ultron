import re

from .llm import LLMError, complete
from .prompts import SPEECH

CODE_BLOCK = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+", re.MULTILINE)
LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
ADDRESS = re.compile(r"https?://\S+")
SHORT_ENOUGH = 450


def say_identifier(match: re.Match) -> str:
    name = re.sub(r"\(.*?\)", "", match.group(1))
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return re.sub(r"[^\w\s.+#-]|_", " ", name).strip()


def clean(text: str) -> str:
    text = CODE_BLOCK.sub("\n", text)
    text = TABLE_ROW.sub("", text)
    text = LINK.sub(r"\1", text)
    text = ADDRESS.sub("the link on screen", text)
    text = re.sub(r"`([^`]+)`", say_identifier, text)
    text = re.sub(r"^\s*#+\s*(.+)$", r"\1.", text, flags=re.MULTILINE)
    text = LIST_ITEM.sub("", text)
    text = re.sub(r"[*_`>|~]", "", text)
    lines = [line.strip() for line in text.splitlines() if re.search(r"\w", line)]
    return " ".join(line if line[-1] in ".!?:;,”\"'" else f"{line}." for line in lines)


def is_simple(text: str) -> bool:
    has_structure = CODE_BLOCK.search(text) or TABLE_ROW.search(text) or len(LIST_ITEM.findall(text)) > 1
    return not has_structure and len(text) <= SHORT_ENOUGH


def without_model(text: str) -> str:
    spoken = clean(text)
    if len(spoken) > 600:
        spoken = spoken[:600].rsplit(". ", 1)[0].rstrip(".") + ". The rest is on screen."
    elif CODE_BLOCK.search(text):
        spoken = f"{spoken} The code is on screen.".strip()
    return spoken


async def prepare(text: str, client) -> str:
    if is_simple(text) or client is None:
        return without_model(text)
    messages = [{"role": "system", "content": SPEECH.render()}, {"role": "user", "content": f"Answer:\n{text[:6000]}"}]
    try:
        spoken = clean(await complete(client, messages))
    except LLMError:
        spoken = ""
    return spoken or without_model(text)
