"""Layout CSS carried by Classic Oxygen's native section padding settings."""

from hashlib import sha256
import re

# Oxygen applies these breakpoints below 992 and 480 CSS pixels.
_BREAKPOINTS = (("desktop", 0), ("tablet", 991), ("phone", 479))
_SIDES = ("top", "right", "bottom", "left")
_NUMBER = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")
_LENGTH = re.compile(rf"{_NUMBER.pattern}(?:px|em|rem|%|vw|vh|vmin|vmax|ch|ex|cm|mm|in|pc|pt)", re.I)


def section_padding(responsive):
    """Return a deterministic class and scoped CSS for portable padding values."""
    styles = (responsive or {}).get("styles")
    if not isinstance(styles, dict):
        return "", ""
    rules = []
    for name, width in _BREAKPOINTS:
        states = styles.get(name)
        original = states.get("default") if isinstance(states, dict) else None
        if not isinstance(original, dict):
            continue
        declarations = []
        for side in _SIDES:
            prop = f"container-padding-{side}"
            value = original.get(prop)
            if type(value) not in (str, int, float):
                continue
            value = str(value).strip()
            if _NUMBER.fullmatch(value):
                unit = original.get(f"{prop}-unit", "px")
                value += unit if isinstance(unit, str) else ""
            if _LENGTH.fullmatch(value):
                declarations.append(f"padding-{side}:{value}")
        if declarations:
            rules.append((width, ";".join(declarations)))
    if not rules:
        return "", ""

    signature = "\n".join(f"{width}:{declarations}" for width, declarations in rules)
    scope = "devtb-oxygen-padding-" + sha256(signature.encode()).hexdigest()[:16]
    css = []
    for width, declarations in rules:
        rule = f".{scope}{{{declarations}}}"
        css.append(f"@media (max-width: {width}px){{{rule}}}" if width else rule)
    return scope, "\n".join(css)


def section_stylesheet(elements):
    """Collect deduplicated rules for Oxygen section classes present in the tree."""
    rules = {}

    def visit(element):
        if not isinstance(element, dict):
            return
        settings = element.get("settings")
        classes = settings.get("_site_style_class", "") if isinstance(settings, dict) else ""
        responsive = element.get("responsive")
        if isinstance(classes, str) and "devtb-oxygen-padding-" in classes and isinstance(responsive, dict):
            scope, css = section_padding(responsive)
            if scope and scope in classes.split():
                rules[scope] = css
        children = element.get("elements")
        if isinstance(children, list):
            for child in children:
                visit(child)

    for element in elements:
        visit(element)
    return "\n".join(rules.values())
