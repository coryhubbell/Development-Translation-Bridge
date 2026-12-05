"""Convert Divi 5 Theme Builder portability exports into migration packages."""

from __future__ import annotations

import base64
from collections import Counter
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re

from .blocks import parse_block_markup
from .divi5 import Divi5Parser, _CONTAINER_TYPES, _WIDGET_TYPES, _native_value
from .divi_theme_design import apply_presets, at, merge, obj, resolve, rules_for, variables
from .export_archive import MAX_UNCOMPRESSED_BYTES
from .portable_markup import has_active_markup, portable_url
from .universal import UniversalDocument, UniversalElement
from ..site_migration import ContentInventory, SiteExport, SitePage, slugify


_CONTEXT = "et_theme_builder"
_AREAS = ("header", "body", "footer")
_TEMPLATES = {
    "singular:post_type:post:all": "single-post", "singular:post_type:page:all": "page",
    "archive:taxonomy:category:all": "category", "archive:user:all": "author",
    "search": "search", "404": "404",
}
_DYNAMIC = {"post-title", "post-content", "menu"}
_STYLED = {*_CONTAINER_TYPES, "text", "heading", "button"} - {"placeholder"}
_IMAGE_DATA = {
    b"\x89PNG\r\n\x1a\n": ("png", "image/png"), b"\xff\xd8\xff": ("jpg", "image/jpeg"),
    b"GIF87a": ("gif", "image/gif"), b"GIF89a": ("gif", "image/gif"),
}


def _export(path):
    if path.stat().st_size > MAX_UNCOMPRESSED_BYTES:
        raise ValueError(f"Divi export exceeds the supported size: {path.name}")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a Divi export object in {path.name}")
    return data


def _layout_markup(record, identifier):
    if isinstance(record, str):
        return record
    data = obj(record)
    return _layout_markup(obj(data.get("data"))[identifier], identifier) if identifier in obj(data.get("data")) else data.get("post_content", "")


def _component_records(value):
    records = obj(value)
    if "items" in records and "order" in records:
        return obj(records["items"])
    return records


def _component_sources(export, additional):
    components = dict(_component_records(export.get("components")))
    for layout in obj(export.get("layouts")).values():
        components.update(_component_records(obj(layout).get("components")))
    if additional:
        records = _component_records(additional.get("components") or additional.get("data"))
        if not records:
            raise ValueError("The Divi component export contains no component records")
        components.update(records)

    library = {}
    for key, item in components.items():
        identifier = str(key)
        markup = _layout_markup(item, identifier)
        if not isinstance(markup, str) or not markup:
            markup = obj(item).get("content")
        if isinstance(markup, str) and markup:
            library[identifier] = parse_block_markup(markup)
    return library


def _expand_components(blocks, library, usage, rebuild, active=(), slots=None, budget=None):
    """Materialize reusable layouts while retaining slot content at each instance."""
    budget = budget if budget is not None else [30_000]
    for original in blocks:
        budget[0] -= 1
        if budget[0] < 0:
            raise ValueError("Divi layout exceeds the supported component expansion size")
        block = dict(original)
        name = block.get("blockName")
        attrs = obj(block.get("attrs"))
        children = block.get("innerBlocks") or []
        if name == "divi/global-layout":
            identifier = str(attrs.get("globalModule") or "")
            if identifier in active or len(active) >= 24:
                rebuild.append({"type": "divi-component", "id": identifier, "reason": "Review the cyclic or deeply nested component reference."})
                continue
            template = library.get(identifier)
            if template:
                usage[identifier] += 1
                filled = {str(obj(child.get("attrs")).get("slotId")): child.get("innerBlocks", [])
                          for child in children if child.get("blockName") == "divi/global-slot"}
                if attrs.get("localAttrs") or attrs.get("localAttrOverridePaths"):
                    rebuild.append({"type": "divi-component-overrides", "id": identifier,
                                    "reason": "Review per-instance attribute overrides on the destination."})
                yield from _expand_components(template, library, usage, rebuild, (*active, identifier), filled, budget)
                continue
            rebuild.append({"type": "divi-component", "id": identifier,
                            "reason": "Supply the Component Manager export. Inline snapshot content is retained when available."})
            yield from _expand_components(children, library, usage, rebuild, (*active, identifier), slots, budget)
            continue
        if name == "divi/global-slot":
            replacement = (slots or {}).get(str(attrs.get("slotId")), children)
            yield from _expand_components(replacement, library, usage, rebuild, active, None, budget)
            continue
        block["innerBlocks"] = list(_expand_components(children, library, usage, rebuild, active, slots, budget))
        yield block


def _media_entry(value):
    if not isinstance(value, str) or len(value) > MAX_UNCOMPRESSED_BYTES:
        return None
    try:
        decoded = base64.b64decode(value, validate=True)
    except ValueError:
        return None
    for magic, (suffix, mime) in _IMAGE_DATA.items():
        if decoded.startswith(magic):
            return suffix, mime, decoded
    return None


class _Media:
    def __init__(self, sources, target):
        self.embedded = {}
        self.assets = {}
        self.target = target
        for source in sources:
            for url, item in obj(source.get("images")).items():
                self.embedded[url] = obj(item).get("encoded")

    def image(self, url):
        if url.startswith("data:image/"):
            candidate = url.partition(";base64,")[2]
        else:
            candidate = self.embedded.get(url)
        media = _media_entry(candidate)
        if media is None:
            return url if not url.startswith("data:") else ""
        suffix, mime, content = media
        if self.target == "gutenberg":
            return f"data:{mime};base64,{candidate}"
        path = f"assets/divi/{sha256(content).hexdigest()}.{suffix}"
        self.assets[path] = content
        return path


def _html_block(name):
    return {"widget_type": "html", "html": f'<p data-devtb-dynamic="{name}">WordPress supplies this content.</p>'}


def _convert_layout(identifier, record, library, specs, values, media):
    markup = _layout_markup(record, identifier)
    if not isinstance(markup, str) or not markup:
        raise ValueError(f"Divi layout {identifier} contains no supported block markup")
    rebuild, rules, responsive = [], [], set()
    used_presets, used_values, missing, unresolved, modules = set(), set(), set(), set(), set()
    version, counts, components = Counter(), Counter(), Counter()
    blocks = list(_expand_components(parse_block_markup(markup), library, components, rebuild))
    index, placeholders = 0, 0

    def visit(block):
        nonlocal index, placeholders
        block_name = block.get("blockName") or ""
        name = block_name.removeprefix("divi/")
        source_attrs = obj(block.get("attrs"))
        if isinstance(source_attrs.get("builderVersion"), str):
            version[source_attrs["builderVersion"]] += 1
        attrs = apply_presets(block_name, source_attrs, specs, used_presets, missing)
        attrs = resolve(attrs, values, used_values, unresolved)
        index += 1
        token = f"devtb-divi-{slugify(identifier)}-{index}"
        settings = {}
        block["attrs"] = attrs
        if name in _STYLED:
            compiled, queries = rules_for(attrs, name, token)
            rules.extend(compiled)
            responsive.update(queries)
            if compiled:
                settings["_site_style_class"] = token
        if name in _DYNAMIC:
            modules.add(name)
            block["portable"] = _html_block(name)
        elif name in {"image", "button", "heading", "text"}:
            if name == "image":
                image = obj(_native_value(attrs, "image", "innerContent"))
                url = image.get("src")
                if isinstance(url, str) and url:
                    image["src"] = media.image(url) if url.startswith("data:image/") or portable_url(url) else ""
                    counts["images"] += bool(image["src"])
                elif "post_featured_image" in str(source_attrs):
                    block["portable"] = _html_block("featured-image")
                else:
                    block["portable"] = _html_block("image")
            elif name == "button":
                button = obj(_native_value(attrs, "button", "innerContent"))
                url = button.get("url") or button.get("linkUrl")
                if url := portable_url(url):
                    settings["link"] = {"url": url}
                    counts["links"] += 1
                elif button.get("text"):
                    placeholders += 1
            elif name == "heading":
                counts["headings"] += bool(_native_value(attrs, "title", "innerContent"))
                if not _native_value(attrs, "title", "innerContent"):
                    block["portable"] = _html_block("dynamic-heading")
            else:
                text = _native_value(attrs, "content", "innerContent")
                if isinstance(text, str):
                    if has_active_markup(text):
                        rebuild.append({"type": "divi-markup", "reason": "Review active source markup preserved as text."})
                        settings["editor"] = f"<pre>{escape(text)}</pre>"
                    else:
                        inventory = ContentInventory(text)
                        counts.update(inventory.counts())
                        placeholders += inventory.links.count("#")
                        settings["editor"] = text
            if settings:
                block.setdefault("portable", {})["settings"] = settings
        elif name not in _CONTAINER_TYPES and name not in _WIDGET_TYPES:
            modules.add(name)
            block["portable"] = {"widget_type": "html", "html": f"<p>{escape(name.replace('-', ' ').title())} needs destination setup.</p>"}
        elif settings:
            block["portable"] = {"settings": settings}
        for child in block["innerBlocks"]:
            visit(child)

    for block in blocks:
        visit(block)
    if modules:
        rebuild.append({"type": "divi-module", "modules": sorted(modules), "reason": "Review dynamic content, navigation, queries, forms, and commerce on the destination."})
    if unresolved:
        rebuild.append({"type": "divi-variable", "names": sorted(unresolved), "reason": "Supply these dynamic or missing values on the destination."})
    if missing:
        rebuild.append({"type": "divi-preset", "ids": sorted(missing), "reason": "Review missing presets on the destination."})
    if placeholders:
        rebuild.append({"type": "divi-link", "count": placeholders, "reason": "Supply destinations for source links and buttons without a URL."})
    details = {"presets": sorted(used_presets), "variables": sorted(used_values), "components": dict(components)}
    document = Divi5Parser().parse_blocks(blocks, {})
    return document, "\n".join(rules), sorted(responsive), dict(counts), rebuild, details, version


def _assignments(source, layouts, issues):
    result = []
    claimed = set()
    wp = {}
    default_slots = {}
    for index, value in enumerate(source, 1):
        item = obj(value)
        title = str(item.get("title") or f"Divi Template {index}")
        included = item.get("use_on") or []
        excluded = item.get("exclude_from") or []
        slots = {}
        for area in _AREAS:
            assignment = obj(obj(item.get("layouts")).get(area))
            identifier = str(assignment.get("id") or "")
            if identifier == "0":
                identifier = ""
            enabled = assignment.get("enabled", True) is not False
            slots[area] = {"id": identifier, "enabled": enabled}
            if enabled and identifier and identifier not in layouts:
                issues.append({"type": "divi-layout", "id": identifier, "reason": "An assigned layout is missing from the export."})
        default = item.get("default") is True
        status = item.get("enabled", True) is not False
        name = slugify(title) or "layout"
        path = "/" if default and status and "/" not in claimed else f"/templates/{name}/"
        if path in claimed:
            path = f"/templates/{name}-{index}/"
        claimed.add(path)
        result.append({"id": str(index), "title": title, "route": path, "default": default,
                       "enabled": status, "include": included, "exclude": excluded, "layouts": slots})
        if default and status and not default_slots:
            default_slots = {area: entry["id"] for area, entry in slots.items() if entry["enabled"] and entry["id"] in layouts}

    for item in result:
        if not item["enabled"]:
            continue
        selected = {}
        for area, entry in item["layouts"].items():
            if entry["enabled"]:
                identifier = entry["id"] or (default_slots.get(area, "") if area != "body" else "")
                if identifier in layouts:
                    selected[area] = identifier
        item["resolved_layouts"] = selected
        targets = ["index", "page", "single"] if item["default"] else [_TEMPLATES.get(rule) for rule in item["include"] if isinstance(rule, str)]
        if item["exclude"] or not targets or None in targets:
            issues.append({"type": "divi-assignment", "template": item["title"], "reason": "Recreate this source condition on the destination."})
            continue
        applied = []
        for name in targets:
            if name in wp and item["default"]:
                continue
            if name in wp and name not in {"page", "index", "single"}:
                issues.append({"type": "divi-assignment", "template": item["title"], "reason": f"Review the conflicting WordPress {name} assignment."})
                continue
            wp[name] = selected
            applied.append(name)
        item["wordpress_templates"] = applied
    return result, wp


def load_divi_theme_builder(path: Path, target: str, component_path: Path | None = None) -> SiteExport | None:
    source = _export(path)
    if source.get("context") != _CONTEXT:
        return None
    source_layouts = obj(source.get("layouts"))
    if not isinstance(source.get("templates"), list) or not source_layouts:
        raise ValueError("Divi Theme Builder export requires templates and layouts")
    if any(not re.fullmatch(r"[0-9]+", key) for key in source_layouts):
        raise ValueError("Divi Theme Builder export has invalid layout IDs")
    additional = _export(component_path) if component_path else {}
    library = _component_sources(source, additional)
    specs = merge(obj(additional.get("presets")), obj(source.get("presets")))
    values = {**variables(additional), **variables(source)}
    media = _Media([additional, source, *(obj(item) for item in source_layouts.values())], target)
    issues = []
    assignments, wp = _assignments(source["templates"], source_layouts, issues)
    layouts, versions = {}, Counter()
    dependencies = []
    for identifier, record in source_layouts.items():
        document, stylesheet, queries, counts, rebuild, design, seen = _convert_layout(identifier, record, library, specs, values, media)
        versions.update(seen)
        area = str(obj(record).get("post_type") or "").removeprefix("et_").removesuffix("_layout")
        area = area if area in _AREAS else "layout"
        dependencies.append({"type": "divi-layout-design", "id": identifier, **design})
        layouts[identifier] = SitePage(
            identifier, f"{area.title()} {identifier}", area, path.name, f"/divi-layouts/{identifier}/",
            document, source_counts=counts, rebuild=rebuild, stylesheet=stylesheet, media_queries=queries,
            placement={"global": bool(at(record, "theme_builder.is_global"))},
        )

    pages = list(layouts.values()) if target == "gutenberg" else []
    links = "".join(f'<li><a href="{escape(item["route"])}">{escape(item["title"])}</a></li>' for item in assignments if item["route"] != "/")
    for item in assignments:
        parts = [layouts[identifier] for identifier in item.get("resolved_layouts", {}).values()]
        heading = UniversalElement(id="", widget_type="heading", settings={"title": item["title"], "header_size": "h1"})
        elements = [heading]
        counts = Counter()
        for part in parts:
            elements.extend(part.document.elements)
            counts.update(part.source_counts)
        if item["route"] == "/" and links:
            elements.append(UniversalElement(id="", widget_type="html", settings={"html": f'<nav aria-label="Template previews"><ul>{links}</ul></nav>'}))
        pages.append(SitePage(
            f"template-{item['id']}", item["title"], "page", path.name, item["route"], UniversalDocument(elements),
            source_counts=dict(counts), rebuild=[entry for part in parts for entry in part.rebuild],
            stylesheet="\n".join(part.stylesheet for part in parts if part.stylesheet),
            media_queries=sorted({query for part in parts for query in part.media_queries}), placement=item,
        ))
    version = next(iter(versions), "") if len(versions) == 1 else ""
    if versions:
        dependencies.append({"type": "divi-builder-versions", "values": sorted(versions)})
    return SiteExport("divi-5", "theme-builder", pages, version, dependencies, issues, media.assets,
                      template_assignments=assignments, wordpress_templates=wp)
