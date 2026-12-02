"""Resolve the portable subset of Divi Theme Builder design data."""

from __future__ import annotations

from copy import deepcopy
import json
import re


_BREAKPOINTS = {"desktop": "", "tablet": "(max-width: 980px)", "phone": "(max-width: 767px)"}
_CSS_VALUE = re.compile(r"[a-zA-Z0-9#.%(),/+'\" _-]+")
_COLOR = re.compile(r"#[a-fA-F0-9]{3,8}|[a-zA-Z]+|(?:rgba?|hsla?)\([0-9.+\-,%/ ]+\)")
_LENGTH = re.compile(r"(?:[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:px|em|rem|%|vw|vh)?|auto|normal|(?:clamp|min|max|calc)\([0-9.+\-,%/* ()a-z]+\))")
_FONT_PROPERTIES = {"color": "color", "size": "font-size", "lineHeight": "line-height", "weight": "font-weight",
                    "family": "font-family", "textAlign": "text-align", "letterSpacing": "letter-spacing"}


def obj(value):
    return value if isinstance(value, dict) else {}


def at(value, path):
    for key in path.split("."):
        value = obj(value).get(key)
    return value


def merge(base, local):
    """Apply overrides recursively while preserving inherited sibling properties."""
    result = deepcopy(base)
    for key, value in local.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _find_group(attrs, name):
    if name in attrs:
        return attrs[name]
    for value in attrs.values():
        if isinstance(value, dict) and (found := _find_group(value, name)) is not None:
            return found
    return None


def _assign(attrs, path, value):
    parts = path.split(".")
    for part in parts[:-1]:
        attrs[part] = obj(attrs.get(part))
        attrs = attrs[part]
    attrs[parts[-1]] = value


def variables(export):
    result = {}
    for value in export.get("global_variables") or []:
        item = obj(value)
        identifier, static = item.get("id"), item.get("value")
        if item.get("status", "active") == "active" and isinstance(identifier, str) and isinstance(static, (str, int, float)):
            result[identifier] = str(static)
    for entry in export.get("global_colors") or []:
        if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str):
            item = obj(entry[1])
            if item.get("status", "active") == "active" and isinstance(item.get("color"), str):
                result[entry[0]] = item["color"]
    return result


def resolve(value, values, used, unresolved, active=()):
    if isinstance(value, dict):
        return {key: resolve(child, values, used, unresolved, active) for key, child in value.items()}
    if isinstance(value, list):
        return [resolve(child, values, used, unresolved, active) for child in value]
    if not isinstance(value, str) or not value.startswith("$variable(") or not value.endswith(")$"):
        return value
    try:
        name = at(json.loads(value[10:-2]), "value.name")
    except ValueError:
        name = None
    if isinstance(name, str) and name in values and name not in active and len(active) < 20:
        used.add(name)
        return resolve(values[name], values, used, unresolved, (*active, name))
    if name == "home_url":
        return "/"
    unresolved.add(name if isinstance(name, str) else "invalid variable reference")
    return ""


def apply_presets(name, attrs, presets, used, missing):
    module = obj(at(presets, "module")).get(name, {})
    requested = attrs.get("modulePreset")
    requested = requested if isinstance(requested, list) else []
    default = obj(module).get("default")
    compiled = {}
    for identifier in requested or ([default] if isinstance(default, str) else []):
        if not isinstance(identifier, str):
            continue
        if identifier == "default":
            identifier = default
        if not isinstance(identifier, str) or not identifier:
            continue
        item = obj(at(module, "items")).get(identifier)
        if not isinstance(item, dict):
            missing.add(identifier)
            continue
        used.add(identifier)
        compiled = merge(compiled, obj(item.get("attrs") or item.get("renderAttrs")))

    for path, group in obj(attrs.get("groupPreset")).items():
        group = obj(group)
        options = obj(at(presets, "group")).get(group.get("groupName"), {})
        for identifier in group.get("presetId") or []:
            if not isinstance(identifier, str):
                continue
            item = obj(at(options, "items")).get(identifier)
            key = obj(item).get("groupId")
            found = _find_group(obj(obj(item).get("attrs")), key) if isinstance(key, str) else None
            if not isinstance(found, dict):
                missing.add(identifier)
                continue
            if "." not in path:
                path = f"module.decoration.{key}"
            _assign(compiled, path, merge(obj(at(compiled, path)), found))
            used.add(identifier)
    return merge(compiled, attrs)


def _style_value(prop, value):
    if type(value) in (str, int, float):
        value = str(value).strip()
        if value and len(value) <= 180 and _CSS_VALUE.fullmatch(value):
            if prop.endswith("color"):
                return value if _COLOR.fullmatch(value) else ""
            if prop in {"font-family", "text-align", "font-weight", "display", "flex-wrap", "flex-direction", "align-items", "justify-content"}:
                return value if re.fullmatch(r"[a-zA-Z0-9,'\" _-]+", value) else ""
            return value if _LENGTH.fullmatch(value) else ""
    return ""


def _fields(attrs, path, device):
    return obj(at(attrs, f"{path}.{device}.value"))


def _declarations(attrs, name, device):
    target = "title.decoration.font.font" if name == "heading" else "decoration.bodyFont.body.font"
    if name == "button":
        target = "button.decoration.font.font"
    declarations = {dest: raw for key, dest in _FONT_PROPERTIES.items()
                    if (raw := _fields(attrs, target, device).get(key)) is not None}
    for path in ("module.decoration", "button.decoration") if name == "button" else ("module.decoration",):
        for key in ("padding", "margin"):
            spacing = obj(_fields(attrs, f"{path}.spacing", device).get(key))
            declarations.update({f"{key}-{edge}": spacing[edge] for edge in ("top", "right", "bottom", "left") if edge in spacing})
        background = _fields(attrs, f"{path}.background", device).get("color")
        if background is not None:
            declarations["background-color"] = background
        sizing = _fields(attrs, f"{path}.sizing", device)
        for key, prop in (("width", "width"), ("maxWidth", "max-width"), ("minHeight", "min-height")):
            if key in sizing:
                declarations[prop] = sizing[key]
    return {prop: safe for prop, value in declarations.items() if (safe := _style_value(prop, value))}


def rules_for(attrs, name, token):
    rules, queries = [], []
    for device, query in _BREAKPOINTS.items():
        decls = _declarations(attrs, name, device)
        if not decls:
            continue
        selector = f".{token}, .{token} > .wp-element-button" if name == "button" else f".{token}"
        body = f"{selector} {{ " + " ".join(f"{key}: {value};" for key, value in decls.items()) + " }"
        if query:
            body = f"@media {query} {{ {body} }}"
            queries.append(query)
        rules.append(body)
    return rules, queries
