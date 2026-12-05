"""Expand Bricks component instances using the saved definition tree."""

from __future__ import annotations


def _id(value) -> str:
    return str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""


def component_records(value) -> dict:
    if isinstance(value, dict):
        value = value.values()
    elif not isinstance(value, list):
        return {}
    records = {}
    for record in value:
        if not isinstance(record, dict):
            continue
        component_id = _id(record.get("id"))
        elements = record.get("elements")
        if component_id and isinstance(elements, list):
            index = _index(elements)
            if component_id in index:
                records[component_id] = index
    return records


def _children(element: dict) -> list:
    value = element.get("children")
    return value if isinstance(value, list) else []


def _index(elements: list) -> dict:
    return {_id(element.get("id")): element for element in elements
            if isinstance(element, dict) and _id(element.get("id"))}


def expand_components(elements: list[dict], library: dict) -> tuple[list[dict], list[dict]]:
    """Resolve each instance in its own ID scope and report destination work."""
    pending = list(elements)
    while pending:
        element = pending.pop()
        if _id(element.get("cid")):
            break
        pending.extend(child for child in _children(element) if isinstance(child, dict))
    else:
        return elements, []

    findings = []
    budget = 30_000

    def expand(element, index, active, ancestors, depth, prefix="", instance_id=""):
        nonlocal budget
        budget -= 1
        if depth > 100 or budget < 0:
            raise ValueError("The Bricks element tree exceeds the supported size")

        original_id = _id(element.get("id"))
        element_id = instance_id or (prefix + original_id if original_id else "")
        if original_id and original_id in ancestors:
            raise ValueError("The Bricks element tree contains a cyclic child reference")
        ancestors = ancestors | {original_id} if original_id else ancestors
        children = []
        for reference in _children(element):
            child = reference if isinstance(reference, dict) else index.get(_id(reference))
            if child is not None:
                children.append(expand(child, index, active, ancestors, depth + 1, prefix))

        component_id = _id(element.get("cid"))
        if not component_id:
            return {**element, "id": element_id, "children": children}

        scope = library.get(component_id, {})
        root = scope.get(component_id)
        if component_id in active or len(active) >= 32:
            reason = "Review the cyclic or deeply nested Bricks component reference"
        elif root is None:
            reason = "Supply the Bricks component definition"
        else:
            if children or any(element.get(key) for key in (
                "settings", "properties", "propValues", "variant", "slots", "conditions",
            )):
                findings.append({"element": element_id, "type": "bricks-component-overrides",
                                 "reason": "Review Bricks component instance values and slot placement"})
            # A definition can contain detached roots. Bricks renders the node with the component ID.
            resolved = expand(root, scope, active | {component_id}, set(), depth + 1,
                              element_id + "--", element_id)
            if not children:
                return {**resolved, "parent": element.get("parent")}
            return {"id": element_id, "name": "block", "parent": element.get("parent"),
                    "children": [{**resolved, "id": element_id + "--component"}, *children]}

        findings.append({"element": element_id, "type": "bricks-component", "reason": reason})
        fallback = {**element, "id": element_id, "children": children}
        if not element.get("settings"):
            fallback["name"] = "block"
        return fallback

    index = _index(elements)
    return [expand(element, index, set(), set(), 0) for element in elements
            if element.get("parent") in (0, "0", "", None)], findings
