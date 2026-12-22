import ast
import json
import re
from html.parser import HTMLParser

PAIRS = {")": "(", "]": "[", "}": "{"}
CONTAINERS = {
    "html", "head", "body", "header", "footer", "main", "nav", "section", "article", "aside", "div", "ul", "ol", "table", "form",
    "button", "a", "span", "strong", "em", "h1", "h2", "h3", "h4", "h5", "h6", "script", "style", "title", "select", "textarea",
}
BEFORE_REGEX = re.compile(r"(?:^|[(,=:\[!&|?{};+\-*%<>~^]|\b(?:return|typeof|case|in|of|do|else|void|delete|throw|await|yield))\s*$")


def open_bracket(text: str, scripted: bool) -> tuple[int, str] | None:
    stack: list[tuple[str, int]] = []
    position, line, size = 0, 1, len(text)
    while position < size:
        char, pair = text[position], text[position:position + 2]
        if char == "\n":
            line += 1
        elif pair == "/*":
            end = text.find("*/", position + 2)
            if end < 0:
                return line, "/*"
            line += text.count("\n", position, end)
            position = end + 1
        elif scripted and pair == "//":
            end = text.find("\n", position)
            position = (end if end >= 0 else size) - 1
        elif char == "`" and scripted or char == "}" and stack and stack[-1][0] == "${":
            if char == "}":
                stack.pop()
            elif char == "`":
                stack.append(("`", line))
            position += 1
            while position < size and text[position] != "`" and text[position:position + 2] != "${":
                line += text[position] == "\n"
                position += 2 if text[position] == "\\" else 1
            if position >= size:
                return stack[-1][1], "`"
            if text[position] == "`":
                stack.pop()
            else:
                stack.append(("${", line))
                position += 1
        elif char in "\"'":
            position += 1
            while position < size and text[position] not in (char, "\n"):
                position += 2 if text[position] == "\\" else 1
            if position >= size or text[position] == "\n":
                return line, char
        elif scripted and char == "/" and BEFORE_REGEX.search(text[max(0, position - 40):position]):
            position += 1
            inside = False
            while position < size and text[position] != "\n" and (inside or text[position] != "/"):
                inside = text[position] == "[" or inside and text[position] != "]"
                position += 2 if text[position] == "\\" else 1
        elif char in "([{":
            stack.append((char, line))
        elif char in PAIRS:
            if not stack or stack[-1][0] != PAIRS[char]:
                return line, char
            stack.pop()
        position += 1
    return (stack[-1][1], stack[-1][0]) if stack else None


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open: list[tuple[str, int]] = []
        self.problem: tuple[int, str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag in CONTAINERS:
            self.open.append((tag, self.getpos()[0]))

    def handle_endtag(self, tag):
        if tag not in CONTAINERS or self.problem:
            return
        if self.open and self.open[-1][0] == tag:
            self.open.pop()
        else:
            self.problem = (self.open[-1][1], self.open[-1][0]) if self.open else (self.getpos()[0], tag)


def problem(name: str, text: str) -> tuple[int, str] | None:
    if name.endswith(".html"):
        page = Tags()
        page.feed(text)
        page.close()
        found = page.problem or ((page.open[-1][1], page.open[-1][0]) if page.open else None)
        return found and (found[0], f"The <{found[1]}> tag is not opened and closed correctly")
    if name.endswith((".js", ".mjs", ".ts", ".css")):
        found = open_bracket(text, not name.endswith(".css"))
        return found and (found[0], f"The {found[1]} is not opened and closed correctly")
    try:
        if name.endswith(".py"):
            ast.parse(text)
        elif name.endswith(".json"):
            json.loads(text)
    except (SyntaxError, ValueError) as error:
        return getattr(error, "lineno", None) or 1, "The code has a syntax error"
    return None


def run(sources: dict[str, str]) -> list[dict]:
    found = ((name, problem(name, text)) for name, text in sources.items())
    return [
        {"file": name, "line": item[0], "kind": "error", "target": None, "title": item[1], "detail": "The file cannot be read correctly until this is repaired."}
        for name, item in found if item
    ]
