"""Read the portable subset of an Oxygen 6 site settings export."""

from dataclasses import dataclass
import json
import re


BASE = "breakpoint_base"
_BUILTIN_QUERIES = {
    BASE: "",
    "breakpoint_tablet_landscape": "(max-width: 1119px)",
    "breakpoint_tablet_portrait": "(max-width: 1023px)",
    "breakpoint_phone_landscape": "(max-width: 767px)",
    "breakpoint_phone_portrait": "(max-width: 479px)",
}
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
_NUMBER = r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_LENGTH = re.compile(rf"(?:0|{_NUMBER}(?:px|em|rem|%|vw|vh|ch|vmin|vmax))", re.I)
_COLOR = re.compile(r"#[a-f0-9]{3,8}|[a-z]+|(?:rgba?|hsla?)\([0-9.+\-,%/ ]+\)", re.I)
_VARIABLE = re.compile(r"\{var-([a-zA-Z0-9_-]+)\}")
_SIDES = ("top", "right", "bottom", "left")
_VALUE_PATTERNS = {"color": _COLOR, "unit": _LENGTH}


def _object(value):
    return value if isinstance(value, dict) else {}


def _decode(value):
    return json.loads(value) if isinstance(value, str) else value


def _records(data, key):
    records = _decode(data.get(key, []))
    if not isinstance(records, list):
        raise ValueError(f"Expected a list in Oxygen 6 settings field {key}")
    result = {}
    for record in records:
        identifier = _object(record).get("id")
        if not isinstance(identifier, str) or not identifier or identifier in result:
            raise ValueError(f"Invalid or duplicate ID in Oxygen 6 settings field {key}")
        result[identifier] = record
    return result


def _breakpoints(preferences):
    queries = dict(_BUILTIN_QUERIES)
    custom = _object(_decode(preferences)).get("customBreakpoints")
    for bp in custom if isinstance(custom, list) else []:
        bp = _object(bp)
        identifier = bp.get("id")
        low, high = bp.get("minWidth"), bp.get("maxWidth")
        if not isinstance(identifier, str) or identifier in queries:
            continue
        if any(value is not None and (type(value) is not int or not 0 <= value <= 100000)
               for value in (low, high)) or (low and high and low > high):
            continue
        widths = [f"({kind}-width: {value}px)" for kind, value in (("min", low), ("max", high)) if value]
        if widths:
            queries[identifier] = " and ".join(widths)
    return queries


@dataclass
class Oxygen6Settings:
    selectors: dict
    variables: dict
    queries: dict

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not data.keys() & {
            "oxy_selectors_json_string", "variables_json_string", "preferences",
        }:
            raise ValueError("Expected an Oxygen 6 site settings export")
        return cls(_records(data, "oxy_selectors_json_string"),
                   _records(data, "variables_json_string"), _breakpoints(data.get("preferences")))

    def class_name(self, identifier):
        selector = self.selectors.get(identifier, {})
        name = selector.get("name")
        if selector.get("type") == "class" and isinstance(name, str) and _NAME.fullmatch(name):
            return name
        return ""

    def _value(self, raw, kind, variables, stack=()):
        obj = _object(raw)
        if kind == "color" and obj:
            raw = obj.get("value")
        elif kind == "unit" and obj:
            raw = obj.get("style")
            if raw is None and type(obj.get("number")) in (str, int, float) and isinstance(obj.get("unit"), str):
                raw = str(obj["number"]) + obj["unit"]
        if type(raw) not in (str, int, float):
            return ""
        value = str(raw).strip()
        token = _VARIABLE.fullmatch(value)
        if token:
            identifier = token[1]
            if identifier in stack or identifier not in self.variables:
                return ""
            definition = self.variables[identifier]
            name = definition.get("cssVariableName")
            if definition.get("type") != kind or not isinstance(name, str) or not _NAME.fullmatch(name):
                return ""
            raw_values = definition.get("value")
            values = raw_values if _object(raw_values).keys() & self.queries.keys() else {BASE: raw_values}
            declarations = {}
            nested = {}
            for breakpoint, raw_value in values.items():
                if breakpoint not in self.queries or not (converted := self._value(raw_value, kind, nested, (*stack, identifier))):
                    return ""
                declarations[breakpoint] = converted
            if not declarations or (name in variables and variables[name][0] != identifier):
                return ""
            if any(key in variables and value[0] != variables[key][0] for key, value in nested.items()):
                return ""
            variables.update(nested)
            variables[name] = (identifier, declarations)
            return f"var(--{name})"
        return value if _VALUE_PATTERNS[kind].fullmatch(value) else ""

    def stylesheet(self, used_ids):
        """Emit only used class rules and the variables they reference."""
        rules = {breakpoint: [] for breakpoint in self.queries}
        rebuild = []
        variables = {}
        for identifier, selector in self.selectors.items():
            if identifier not in used_ids:
                continue
            path = f".{self.class_name(identifier)}"
            properties = _object(selector.get("properties"))
            unsupported = bool(selector.get("children")) or (
                "properties" in selector and not isinstance(selector["properties"], dict)
            )
            for breakpoint, raw_fields in properties.items():
                fields = _object(raw_fields)
                spacing_group = _object(fields.get("spacing"))
                spacing = _object(spacing_group.get("spacing"))
                padding = _object(spacing.get("padding"))
                typography = _object(fields.get("typography"))
                declarations = []
                supported = [(f"padding-{side}", padding[side], "unit") for side in _SIDES if side in padding]
                if "color" in typography:
                    supported.append(("color", typography["color"], "color"))
                if (not isinstance(raw_fields, dict)
                        or fields.keys() - {"spacing", "typography"} or typography.keys() - {"color"}
                        or spacing_group.keys() - {"spacing"}
                        or spacing.keys() - {"padding"} or padding.keys() - set(_SIDES)):
                    unsupported = True
                for prop, raw, kind in supported:
                    if breakpoint in self.queries and (value := self._value(raw, kind, variables)):
                        declarations.append(f"{prop}:{value}")
                    else:
                        unsupported = True
                if declarations:
                    rules[breakpoint].append(f"{path}{{{';'.join(declarations)}}}")
            if unsupported:
                rebuild.append({"type": "selector-styles", "id": identifier,
                                "reason": "Review Oxygen selector styles or variables that could not be converted"})

        css, media = [], []
        for breakpoint, query in self.queries.items():
            definitions = [f"--{name}:{values[breakpoint]}" for name, (_, values) in variables.items() if breakpoint in values]
            styles = ([":root{" + ";".join(definitions) + "}"] if definitions else []) + rules[breakpoint]
            if styles:
                body = "\n".join(styles)
                css.append(f"@media {query}{{{body}}}" if query else body)
                if query:
                    media.append(query)
        return "\n".join(css), media, rebuild
