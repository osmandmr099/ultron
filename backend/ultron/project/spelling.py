import re
from difflib import get_close_matches

TAGS = set(
    "a abbr address article aside audio b base blockquote body br button canvas caption circle cite code col colgroup data datalist dd defs del details "
    "dfn dialog div dl dt ellipse em embed fieldset figcaption figure footer form g h1 h2 h3 h4 h5 h6 head header hgroup hr html i iframe img input ins kbd label "
    "legend li line link main map mark menu meta meter nav noscript object ol optgroup option output p param path picture polygon polyline pre progress q rect "
    "rp rt ruby s samp script search section select slot small source span stop strong style sub summary sup svg symbol table tbody td template text textarea "
    "tfoot th thead time title tr track tspan u ul use var video wbr area bdi bdo".split()
)
PROPERTIES = set(
    "accent-color align-content align-items align-self all animation animation-delay animation-direction animation-duration animation-fill-mode "
    "animation-iteration-count animation-name animation-play-state animation-timing-function appearance aspect-ratio backdrop-filter backface-visibility background "
    "background-attachment background-blend-mode background-clip background-color background-image background-origin background-position background-repeat "
    "background-size block-size border border-bottom border-bottom-color border-bottom-left-radius border-bottom-right-radius border-bottom-style border-bottom-width "
    "border-collapse border-color border-image border-left border-left-color border-left-style border-left-width border-radius border-right border-right-color "
    "border-right-style border-right-width border-spacing border-style border-top border-top-color border-top-left-radius border-top-right-radius border-top-style "
    "border-top-width border-width bottom box-shadow box-sizing break-after break-before break-inside caption-side caret-color clear clip clip-path color color-scheme "
    "column-count column-gap column-rule column-span column-width columns contain container container-name container-type content counter-increment counter-reset cursor "
    "direction display empty-cells fill filter flex flex-basis flex-direction flex-flow flex-grow flex-shrink flex-wrap float font font-display font-family "
    "font-feature-settings font-kerning font-size font-stretch font-style font-variant font-variation-settings font-weight gap grid grid-area grid-auto-columns "
    "grid-auto-flow grid-auto-rows grid-column grid-column-end grid-column-start grid-gap grid-row grid-row-end grid-row-start grid-template grid-template-areas "
    "grid-template-columns grid-template-rows height hyphens image-rendering inline-size inset isolation justify-content justify-items justify-self left letter-spacing "
    "line-height list-style list-style-image list-style-position list-style-type margin margin-block margin-bottom margin-inline margin-left margin-right margin-top "
    "mask max-height max-width min-height min-width mix-blend-mode object-fit object-position opacity order outline outline-color outline-offset outline-style "
    "outline-width overflow overflow-wrap overflow-x overflow-y overscroll-behavior padding padding-block padding-bottom padding-inline padding-left padding-right "
    "padding-top page-break-after page-break-before page-break-inside perspective place-content place-items place-self pointer-events position quotes resize right rotate "
    "row-gap scale scroll-behavior scroll-margin scroll-margin-top scroll-padding scroll-snap-align scroll-snap-type src stroke stroke-width tab-size table-layout "
    "text-align text-align-last text-decoration text-decoration-color text-decoration-line text-decoration-style text-decoration-thickness text-indent text-overflow "
    "text-rendering text-shadow text-transform text-underline-offset text-wrap top touch-action transform transform-origin transform-style transition transition-delay "
    "transition-duration transition-property transition-timing-function translate unicode-bidi user-select vertical-align visibility white-space width will-change "
    "word-break word-spacing word-wrap writing-mode z-index zoom".split()
)
OPENING_TAG = re.compile(r"<([a-zA-Z][\w-]*)")
DECLARATION = re.compile(r"(?:^|[{;])\s*([a-z-]+)\s*:(?![:\w-]*\s*[,{])", re.IGNORECASE)
HEX = re.compile(r":[^;{}]*?#([0-9a-fA-F]+)\b")


def misspelled(word: str, known: set[str]) -> str | None:
    word = word.lower()
    if word in known or word.startswith("-"):
        return None
    close = get_close_matches(word, known, n=1, cutoff=0.8)
    return close[0] if close else None


def one_edit(word: str, other: str) -> bool:
    short, long = sorted((word, other), key=len)
    start = next((index for index, char in enumerate(short) if char != long[index]), len(short))
    if len(long) - len(short) > 1 or word == other or long[start].isdigit() or short[start:start + 1].isdigit():
        return False
    return short[start:] == long[start + 1:] or short[start + 1:] == long[start + 1:]


def error(name: str, line: int, title: str, detail: str) -> dict:
    return {"file": name, "line": line, "kind": "error", "target": None, "title": title, "detail": detail}


def check_page(name: str, text: str) -> list[dict]:
    found = []
    hidden = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", lambda match: re.sub(r"[^\n]", " ", match.group()), text, flags=re.DOTALL | re.IGNORECASE)
    for number, line in enumerate(hidden.splitlines(), 1):
        for tag in OPENING_TAG.findall(line):
            right = None if "-" in tag else misspelled(tag, TAGS)
            if right:
                found.append(error(name, number, f"Misspelled tag {tag}", f"There is no <{tag}> tag in HTML. It should be <{right}>, in the opening and closing tag."))
    return found


def check_style(name: str, text: str) -> list[dict]:
    found = []
    text = re.sub(r"/\*.*?\*/", lambda match: re.sub(r"[^\n]", " ", match.group()), text, flags=re.DOTALL)
    for number, line in enumerate(text.splitlines(), 1):
        for word in DECLARATION.findall(line):
            right = misspelled(word, PROPERTIES)
            if right:
                found.append(error(name, number, f"Misspelled property {word}", f"{word} is not a CSS property, so the line has no effect. It should be {right}."))
        for value in HEX.findall(line):
            if len(value) not in (3, 4, 6, 8):
                found.append(error(name, number, f"Invalid color #{value}", f"A hex color has 3, 4, 6 or 8 digits, but #{value} has {len(value)}."))
    return found


def unknown_properties(text: str) -> set[str]:
    return {word.lower() for word in DECLARATION.findall(re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)) if not word.startswith("-")} - PROPERTIES


def run(sources: dict[str, str]) -> list[dict]:
    found = []
    for name, text in sources.items():
        if name.endswith(".html"):
            found += check_page(name, text)
        elif name.endswith(".css"):
            found += check_style(name, text)
    return found
