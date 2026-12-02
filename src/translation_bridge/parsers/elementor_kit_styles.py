"""Translate portable style rules from an Elementor website template."""

from __future__ import annotations

from collections import defaultdict
import re

from .elementor4 import _unwrap, atomic_element_type

_TOKEN = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]*")
_LENGTH = re.compile(r"(?:0|[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:px|em|rem|%|vw|vh|ch|vmin|vmax))", re.I)
_COLOR = re.compile(r"#[a-fA-F0-9]{3,8}|[a-zA-Z]+|(?:rgba?|hsla?)\([+\-0-9.,%/ ]+\)", re.I)
_FONT = re.compile(r"[ a-zA-Z0-9_,\-'\"]+")
_COLOR_PROPERTIES = {"color", "background-color", "border-color", "outline-color"}
_LENGTH_PROPERTIES = {
    "font-size", "line-height", "letter-spacing", "word-spacing", "width", "height",
    "min-width", "max-width", "min-height", "max-height", "row-gap", "column-gap", "gap",
    "border-radius", "border-width", "margin", "padding",
}
_TOKEN_PROPERTIES = {
    "font-weight", "font-style", "text-align", "text-transform", "text-decoration",
    "display", "flex-direction", "flex-wrap", "justify-content", "align-items",
    "align-self", "overflow", "object-fit", "border-style",
}
_DIMENSION_SIDES = ("block-start", "inline-end", "block-end", "inline-start")
_VARIABLE_TYPES = {
    "global-color-variable": "color",
    "global-size-variable": "font-size",
    "global-font-variable": "font-family",
}
_STYLED_WIDGETS = {"e-heading", "e-paragraph"}
_ATOMIC_CONTAINERS = {"e-div-block", "e-flexbox", "e-grid"}
_DEFAULT_TAGS = {"e-heading": {f"h{level}" for level in range(1, 7)}, "e-paragraph": {"p"}}
_BREAKPOINTS = {"mobile": 767, "mobile_extra": 880, "tablet": 1024, "tablet_extra": 1200,
                "laptop": 1366, "widescreen": 2400}


def _variables(records):
    values = {}
    for identifier, item in records.items():
        if not isinstance(item, dict) or item.get("deleted") or item.get("deleted_at"):
            continue
        prop = _VARIABLE_TYPES.get(item.get("type"))
        if _TOKEN.fullmatch(identifier) and prop and (value := _value(prop, item.get("value"), {})):
            values[identifier] = (prop, value)
    return values


def _value(prop, raw, variables):
    if isinstance(raw, dict) and raw.get("$$type") in _VARIABLE_TYPES:
        identifier = raw.get("value")
        if not isinstance(identifier, str) or identifier not in variables:
            return ""
        type_prop = variables[identifier][0]
        if prop == type_prop or (type_prop == "color" and prop in _COLOR_PROPERTIES) or (
            type_prop == "font-size" and prop in _LENGTH_PROPERTIES
        ):
            return f"var(--devtb-el-{identifier})"
        return ""
    value = _unwrap(raw)
    if prop in _LENGTH_PROPERTIES:
        if isinstance(value, dict) and "size" in value:
            value = f"{value['size']}{value.get('unit', '')}"
        if isinstance(value, (str, int, float)):
            value = str(value).strip()
            if _LENGTH.fullmatch(value) or value in {"auto", "normal"}:
                return value
            if prop == "line-height" and re.fullmatch(r"\d+(\.\d+)?", value):
                return value
    if not isinstance(value, str):
        return ""
    if prop in _COLOR_PROPERTIES and _COLOR.fullmatch(value):
        return value
    if prop == "font-family" and _FONT.fullmatch(value):
        return value
    if prop in _TOKEN_PROPERTIES and re.fullmatch(r"[a-zA-Z0-9 -]+", value):
        return value
    return ""


def _declarations(props, variables):
    declarations = {}
    omitted = []
    for prop, raw in props.items():
        if prop in {"padding", "margin"} and isinstance(raw, dict) and raw.get("$$type") == "dimensions":
            sides = raw.get("value")
            if isinstance(sides, dict):
                for side, token in sides.items():
                    if side in _DIMENSION_SIDES and (value := _value(prop, token, variables)):
                        declarations[f"{prop}-{side}"] = value
                    else:
                        omitted.append(f"{prop}-{side}")
                continue
        if value := _value(prop, raw, variables):
            declarations[prop] = value
        else:
            omitted.append(prop)
    return declarations, omitted


def _rule_variants(definition, selector, variables, breakpoints):
    rules = []
    omitted = set()
    for variant in definition.get("variants") or []:
        if not isinstance(variant, dict) or not isinstance(variant.get("props"), dict):
            continue
        meta = variant.get("meta") or {}
        if not isinstance(meta, dict):
            continue
        breakpoint = meta.get("breakpoint") or "desktop"
        state = meta.get("state")
        if not isinstance(breakpoint, str) or breakpoint not in breakpoints or state not in (None, "hover", "focus", "focus-visible", "active"):
            omitted.add("unsupported breakpoint or state")
            continue
        declarations, unsupported = _declarations(variant["props"], variables)
        omitted.update(unsupported)
        if declarations:
            pseudo = f":{state}" if state else ""
            match = f"{selector}{pseudo}, {selector}:focus-visible" if state == "hover" else selector + pseudo
            css = " ".join(f"{prop}: {value};" for prop, value in declarations.items())
            rules.append((breakpoint, f"{match} {{ {css} }}"))
    return rules, omitted


class KitStyles:
    """Compile shared definitions and attach their selectors to matching elements."""

    def __init__(self, variables, classes, defaults, settings):
        self.variables = _variables(variables)
        self.classes = classes
        self.defaults = defaults
        self.breakpoints = {"desktop": 0, **_BREAKPOINTS}
        for name in _BREAKPOINTS:
            value = settings.get(f"viewport_{name}")
            if type(value) is int and value > 0:
                self.breakpoints[name] = value
        self.dependencies = []
        for name, records in (("variables", variables), ("classes", classes), ("default-styles", defaults)):
            if records:
                self.dependencies.append({"type": f"elementor-{name}", "count": len(records)})
        self.issues = [
            {"type": "elementor-variable", "id": identifier, "reason": "Review the unsupported variable value on the destination."}
            for identifier, item in variables.items()
            if identifier not in self.variables and isinstance(item, dict) and not (item.get("deleted") or item.get("deleted_at"))
        ]

    def apply(self, source_nodes, elements):
        rules = defaultdict(list)
        applied_classes = set()
        applied_defaults = set()
        local = []
        rebuild = []
        originals = {}

        def index(nodes):
            for raw in nodes:
                if isinstance(raw, dict):
                    if isinstance(raw.get("id"), str):
                        originals[raw["id"]] = raw
                    index(raw.get("elements") or [])

        index(source_nodes)

        def visit(element):
            raw = originals.get(element.id, {})
            kind = atomic_element_type(raw)
            settings = raw.get("settings")
            if kind and isinstance(settings, dict):
                references = _unwrap(settings.get("classes"))
                references = [item for item in references if isinstance(item, str)] if isinstance(references, list) else []
                local_styles = raw.get("styles") or {}
                tag = _unwrap(settings.get("tag")) or {"e-heading": "h2", "e-paragraph": "p"}.get(kind)
                tag = tag if isinstance(tag, str) else ""
                if kind in _STYLED_WIDGETS | _ATOMIC_CONTAINERS:
                    tokens = []
                    if tag in _DEFAULT_TAGS.get(kind, ()) and tag in self.defaults:
                        tokens.append(f"devtb-el-default-{tag}")
                        applied_defaults.add(tag)
                    supported = [reference for reference in references if reference in self.classes]
                    applied_classes.update(supported)
                    tokens.extend(f"devtb-el-class-{reference}" for reference in supported)
                    if local_styles and isinstance(local_styles, dict):
                        token = f"devtb-el-local-{len(local) + 1}"
                        tokens.append(token)
                        local.append((token, local_styles.values()))
                    if tokens:
                        element.settings["_site_style_class"] = " ".join(dict.fromkeys(tokens))
                    unknown = set(references) - self.classes.keys()
                    if unknown:
                        rebuild.append({"type": "elementor-class", "element": element.id, "classes": sorted(unknown),
                                        "reason": "Resolve class references missing from the kit."})
                elif references or local_styles or tag in self.defaults:
                    rebuild.append({"type": "elementor-style", "element": element.id, "widget": kind,
                                    "reason": "Review styles for this widget on the destination."})
            for child in element.elements:
                visit(child)

        for element in elements:
            visit(element)

        def append(definition, token):
            compiled, omitted = _rule_variants(definition, f".{token}", self.variables, self.breakpoints)
            for breakpoint, rule in compiled:
                rules[breakpoint].append(rule)
            if omitted:
                rebuild.append({"type": "elementor-style", "id": definition.get("id", token),
                                "properties": sorted(omitted), "reason": "Review unsupported style values or variants."})

        for tag, definition in self.defaults.items():
            if tag in applied_defaults:
                append(definition, f"devtb-el-default-{tag}")
        for identifier, definition in self.classes.items():
            if identifier in applied_classes:
                append(definition, f"devtb-el-class-{identifier}")
        for token, definitions in local:
            for definition in definitions:
                if isinstance(definition, dict):
                    append(definition, token)

        stylesheet = []
        if rules and self.variables:
            declarations = " ".join(f"--devtb-el-{identifier}: {value};" for identifier, (_, value) in self.variables.items())
            stylesheet.append(f":root {{ {declarations} }}")
        stylesheet.extend(rules["desktop"])
        media = []
        for name in sorted((name for name in rules if name != "desktop"), key=self.breakpoints.__getitem__, reverse=True):
            direction = "min" if name == "widescreen" else "max"
            query = f"({direction}-width: {self.breakpoints[name]}px)"
            media.append(query)
            stylesheet.append(f"@media {query} {{ {' '.join(rules[name])} }}")
        return "\n".join(stylesheet), media, rebuild
