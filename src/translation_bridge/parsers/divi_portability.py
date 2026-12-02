"""Read page and library payloads exported by Divi's portability tool."""

import json
from html import escape
from typing import Any, List, Union


def read_divi_layout(content: Union[str, List[str]]) -> tuple[str, dict[str, str]]:
    """Return ordered layout markup and the export's static content variables."""
    if isinstance(content, list):
        return "\n".join(content), {}
    if not isinstance(content, str):
        return "", {}

    candidate = content.lstrip("\ufeff \t\r\n")
    if not candidate.startswith("{"):
        return content, {}

    export = json.loads(candidate)
    if export.get("context") not in ("et_builder", "et_builder_layouts"):
        raise ValueError("Expected a Divi page or library layout export")

    data = export.get("data")
    if not isinstance(data, (dict, list)) or not data:
        raise ValueError("Divi export contains no layouts")
    records = data.values() if isinstance(data, dict) else data

    layouts = [
        record.get("post_content") if isinstance(record, dict) else record
        for record in records
    ]
    if any(not isinstance(layout, str) or not layout.strip() for layout in layouts):
        raise ValueError("Divi export contains an empty or invalid layout")

    variables = {}
    entries = export.get("global_variables")
    if isinstance(entries, list):
        variables = {
            entry["id"]: entry["value"]
            for entry in entries
            if isinstance(entry, dict)
            and entry.get("status", "active") == "active"
            and entry.get("type") == "strings"
            and isinstance(entry.get("id"), str)
            and isinstance(entry.get("value"), str)
        }
    return "\n".join(layouts), variables


def resolve_divi_variables(value: Any, variables: dict[str, str]) -> Any:
    """Substitute exact references to static text variables in decoded block attributes."""
    if isinstance(value, dict):
        return {key: resolve_divi_variables(child, variables) for key, child in value.items()}
    if isinstance(value, list):
        return [resolve_divi_variables(child, variables) for child in value]
    if not isinstance(value, str) or not value.startswith("$variable(") or not value.endswith(")$"):
        return value

    try:
        descriptor = json.loads(value[len("$variable("):-2])
    except ValueError:
        return value
    if not isinstance(descriptor, dict) or descriptor.get("type") != "content":
        return value
    reference = descriptor.get("value")
    name = reference.get("name") if isinstance(reference, dict) else None
    return variables.get(name, value) if isinstance(name, str) else value


def render_contact_form(labels: list[str], submit: str, title: str = "") -> str:
    """Preserve the form copy without creating an unconfigured submit action."""
    content = "<p>Divi contact form requires manual setup.</p>"
    if title:
        content += f"<p>{escape(title)}</p>"
    if labels:
        content += "<ul>" + "".join(f"<li>{escape(label)}</li>" for label in labels) + "</ul>"
    if submit:
        content += f"<p>Submit button: {escape(submit)}</p>"
    return content
