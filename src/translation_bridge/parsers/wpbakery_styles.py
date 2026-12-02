"""Translate portable rules from a WPBakery-generated stylesheet."""

import re
from typing import Iterator


DESIGN_CLASS = re.compile(r"\.?(vc_custom_\d+)\b")
_SIMPLE_CLASS = re.compile(r"\.([a-zA-Z_][\w-]*)", re.ASCII)
_CSS_TOKEN = re.compile(r'''/\*.*?\*/|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[;{}]''', re.S)
_WIDTH = r"\(\s*(?:min|max)-width\s*:\s*\d{1,5}(?:\.\d+)?px\s*\)"
_MEDIA = re.compile(rf"(?:(?:only\s+)?(?:screen|all)\s+and\s+)?{_WIDTH}(?:\s+and\s+{_WIDTH})*", re.I)
_BOX_PROPERTY = re.compile(
    r"(?:padding|margin)(?:-(?:top|right|bottom|left))?"
    r"|border(?:-(?:top|right|bottom|left))?(?:-(?:width|style|color))?"
    r"|border(?:-(?:top|bottom)-(?:left|right))?-radius"
    r"|background-color|color|font-size|line-height|text-align|opacity|visibility"
)
_VALUE = re.compile(r"[\w#.%, +()/-]+", re.ASCII)
_SAFE_FUNCTIONS = {"rgb", "rgba", "hsl", "hsla", "calc", "min", "max", "clamp"}
_DISPLAY = {"none", "block", "inline", "inline-block", "flex", "inline-flex", "grid", "contents"}


def _blocks(css: str) -> Iterator[tuple[str, str]]:
    """Read rule blocks, keeping braces inside strings and comments inert."""
    depth = 0
    start = body = 0
    for match in _CSS_TOKEN.finditer(css):
        token = match[0]
        if token == ";" and depth == 0:
            start = match.end()
        elif token == "{":
            if depth == 0:
                body = match.end()
            depth += 1
        elif token == "}" and depth:
            depth -= 1
            if depth == 0:
                header = css[start:body - 1].strip()
                yield header, css[body:match.start()]
                start = match.end()


def _declarations(css: str) -> tuple[str, int]:
    clean = []
    skipped = 0
    for part in css.split(";"):
        if not part.strip():
            continue
        prop, equals, value = part.partition(":")
        prop, value = prop.strip().lower(), value.strip()
        bare = re.sub(r"\s*!important$", "", value, flags=re.I).rstrip()
        valid_functions = set(re.findall(r"([a-zA-Z-]+)\(", bare)) <= _SAFE_FUNCTIONS
        supported = _BOX_PROPERTY.fullmatch(prop) or (prop == "display" and bare in _DISPLAY)
        if equals and supported and _VALUE.fullmatch(bare) and valid_functions:
            clean.append(f"{prop}:{bare}" + ("!important" if bare != value else ""))
        else:
            skipped += 1
    return ";".join(clean), skipped


def portable_styles(source: str, hooks: dict[str, str]) -> tuple[str, list[str], int]:
    """Scope supported box styles and visibility rules to new output classes."""
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    output, queries = [], []
    skipped = 0

    def add_rule(header: str, body: str) -> str:
        nonlocal skipped
        selectors = header.split(",")
        matches = [_SIMPLE_CLASS.fullmatch(value.strip()) for value in selectors]
        classes = [hooks[match[1]] for match in matches if match and match[1] in hooks]
        if len(classes) != len(selectors):
            skipped += 1
        declarations, dropped = _declarations(body)
        skipped += dropped if classes else 0
        if classes and declarations:
            return ",".join(f".{name}" for name in classes) + "{" + declarations + "}"
        return ""

    for header, body in _blocks(source):
        media = re.fullmatch(r"@media\s+(.+)", header, re.I | re.S)
        if media:
            query = " ".join(media[1].split())
            if _MEDIA.fullmatch(query):
                rules = "".join(add_rule(h, b) for h, b in _blocks(body))
                if rules:
                    output.append(f"@media {query}{{{rules}}}")
                    queries.append(query)
            else:
                skipped += 1
        elif rule := add_rule(header, body):
            output.append(rule)
    return "\n".join(output), list(dict.fromkeys(queries)), skipped
