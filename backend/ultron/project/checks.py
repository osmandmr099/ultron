import re
from pathlib import PurePosixPath

from . import spelling, structure
from .workspace import Workspace

REFERENCE = re.compile(r"""\b(?:href|src)\s*=\s*["']([^"'#?]+)""", re.IGNORECASE)
IDENTIFIER = re.compile(r"""\bid\s*=\s*["']([^"']+)""", re.IGNORECASE)
CLASS = re.compile(r"""\bclass\s*=\s*["']([^"']+)""", re.IGNORECASE)
STYLE_CLASS = re.compile(r"[.]([a-zA-Z][\w-]*)(?=[^;{}]*[{])")
ID_LOOKUP = re.compile(r"""getElementById\(\s*["']([^"']+)|querySelector(?:All)?\(\s*["']#([\w-]+)""")

CLASS_LOOKUP = re.compile(r"""querySelector(?:All)?\(\s*["'][^"']*\.([\w-]+)|(?:getElementsByClassName|classList\.\w+)\(\s*["']([\w-]+)""")
NUMBER_DATA = re.compile(r"""\bdata-(\w+)\s*=\s*["']-?\d+(?:\.\d+)?["']""")
DATA_LOOKUP = re.compile(r"\bdataset\.(\w+)")


def local_target(page: str, link: str) -> str | None:
    if re.match(r"^(?:[a-z]+:|//)", link, re.IGNORECASE):
        return None
    parts: list[str] = [] if link.startswith("/") else list(PurePosixPath(page).parent.parts)
    for part in link.strip("/").split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return "/".join(parts) or None


def lines_with(pattern: re.Pattern, text: str):
    for number, line in enumerate(text.splitlines(), 1):
        for match in pattern.finditer(line):
            yield number, next(group for group in match.groups() if group)


def missing_references(workspace: Workspace, sources: dict[str, str]) -> list[dict]:
    found = []
    for page in (name for name in sources if name.endswith(".html")):
        for line, link in lines_with(REFERENCE, sources[page]):
            target = local_target(page, link)
            if not target or workspace.has(target):
                continue
            siblings = [name for name in sources if PurePosixPath(name).parent == PurePosixPath(target).parent and name.endswith(PurePosixPath(target).suffix)]
            hint = f" The folder has {', '.join(siblings)}." if siblings else ""
            is_page = target.endswith(".html") or not siblings
            found.append({
                "file": page, "line": line, "kind": "missing" if is_page else "error", "target": target if is_page else None,
                "title": f"{target} does not exist", "detail": f"This page links to {link}, but there is no such file.{'' if is_page else hint}",
            })
    return found


def missing_ids(sources: dict[str, str]) -> list[dict]:
    ids = {value for name, text in sources.items() if name.endswith(".html") for _, value in lines_with(IDENTIFIER, text)}
    added = {value for name, text in sources.items() if name.endswith((".js", ".ts")) for _, value in lines_with(IDENTIFIER, text)}
    return [
        {
            "file": name, "line": line, "kind": "error", "target": None, "title": f"No element has the id {value}",
            "detail": f"The script looks for “{value}”. The pages have these ids: {', '.join(sorted(ids))}.",
        }
        for name, text in sources.items() if name.endswith((".js", ".ts")) and ids
        for line, value in lines_with(ID_LOOKUP, text) if value not in ids | added
    ]


def page_basics(sources: dict[str, str]) -> list[dict]:
    found = []
    for name in (name for name in sources if name.endswith(".html")):
        text = sources[name]
        head = next((number for number, line in enumerate(text.splitlines(), 1) if "<head" in line.lower()), 1)
        if "<head" in text.lower() and not re.search(r"""name\s*=\s*["']viewport""", text, re.IGNORECASE):
            found.append({
                "file": name, "line": head, "kind": "missing", "target": None, "title": "No viewport setting for phones",
                "detail": "Add a viewport meta tag to the head so that the page fits mobile screens.",
            })
        for number, line in enumerate(text.splitlines(), 1):
            if re.search(r"<img\b(?![^>]*\balt\s*=)[^>]*>", line, re.IGNORECASE):
                found.append({
                    "file": name, "line": number, "kind": "suggestion", "target": None, "title": "Image has no alternative text",
                    "detail": "Add an alt attribute that describes the image for screen readers.",
                })
    return found


def odd_classes(sources: dict[str, str]) -> list[dict]:
    used = {word for name, text in sources.items() if name.endswith(".css") for word in STYLE_CLASS.findall(text)}
    used |= {a or b for name, text in sources.items() if name.endswith((".js", ".ts", ".html")) for a, b in CLASS_LOOKUP.findall(text)}
    found = []
    for name in (name for name in sources if name.endswith(".html")):
        for line, value in lines_with(CLASS, sources[name]):
            for word in value.split():
                close = [other for other in used if word not in used and other not in value.split() and spelling.one_edit(word, other)]
                if close:
                    found.append({
                        "file": name, "line": line, "kind": "error", "target": None, "title": f"Class {word} is probably {close[0]}",
                        "detail": f"No style or script uses the class {word}. Write {close[0]} here and keep the other lines.",
                    })
    return found


def text_numbers(sources: dict[str, str]) -> list[dict]:
    numeric = {name.lower() for page, text in sources.items() if page.endswith(".html") for name in NUMBER_DATA.findall(text)}
    found = []
    for name in (name for name in sources if name.endswith((".js", ".ts"))):
        text = sources[name]
        for line, value in lines_with(DATA_LOOKUP, text):
            word = re.escape(value)
            added = re.search(rf"\+=?\s*[\w.\[\]]*\b{word}\b", text)
            converted = re.search(rf"\b(?:Number|parseFloat|parseInt)\([^)]*\b{word}\b|[=(,:]\s*\+\s*[\w.\[\]]*\b{word}\b", text)
            if value.lower() in numeric and added and not converted:
                found.append({
                    "file": name, "line": line, "kind": "error", "target": None, "title": f"dataset.{value} is text, not a number",
                    "detail": f"Values from data attributes are text, so adding them joins the digits. Write Number(...) around dataset.{value} on this line.",
                })
    return found


def run(workspace: Workspace, sources: dict[str, str]) -> list[dict]:
    return [{**item, "source": "check"} for item in missing_references(workspace, sources) + missing_ids(sources) + odd_classes(sources) + text_numbers(sources) + structure.run(sources) + page_basics(sources) + spelling.run(sources)]


def outline(sources: dict[str, str], others: list[str] = ()) -> str:
    lines = [f"- {name}" for name in others if name not in sources]
    for name, text in sources.items():
        parts = []
        if name.endswith(".html"):
            links = sorted({link for _, link in lines_with(REFERENCE, text)})
            ids = sorted({value for _, value in lines_with(IDENTIFIER, text)})
            classes = sorted({word for _, value in lines_with(CLASS, text) for word in value.split()})
            parts = [f"links: {', '.join(links)}", f"ids: {', '.join(ids)}", f"classes: {', '.join(classes)}"]
        elif name.endswith((".js", ".ts", ".jsx", ".tsx", ".py")):
            names = re.findall(r"^\s*(?:export\s+)?(?:async\s+)?(?:function|def|class)\s+(\w+)", text, re.MULTILINE)
            lookups = re.findall(r"""querySelector(?:All)?\(\s*["']([^"']+)|getElementById\(\s*["']([^"']+)""", text)
            parts = [f"functions: {', '.join(names)}", f"looks up: {', '.join(a or b for a, b in lookups)}"]
        elif name.endswith(".css"):
            classes = sorted(set(STYLE_CLASS.findall(text)))
            parts = [f"classes: {', '.join(classes)}"]
        useful = "; ".join(part for part in parts if not part.endswith(": "))
        lines.append(f"- {name}" + (f" ({useful})" if useful else ""))
    return "\n".join(lines)
