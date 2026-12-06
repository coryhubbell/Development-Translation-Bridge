"""Load Oxygen 6 pages and templates for site migration."""

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ..site_migration import ContentInventory, SiteExport, SitePage, slugify
from .oxygen6 import Oxygen6Parser
from .oxygen6_native import (
    CODE_TYPES, HEADINGS, NATIVE_NAMESPACE, STATIC_TYPES, code_content,
    image_details, link_details, node_data, semantic_tag,
)
from .oxygen6_settings import Oxygen6Settings
from .portable_markup import has_active_markup
from .wordpress_export import post_meta, read_wxr


_TEMPLATE_TYPES = {
    "oxygen_header": "header",
    "oxygen_footer": "footer",
    "oxygen_template": "template",
    "oxygen_block": "component",
    "oxygen_popup": "popup",
}


def _walk(nodes):
    for node in nodes:
        if isinstance(node, dict):
            yield node_data(node), node.get("id")
            yield from _walk(node.get("children") or [])


def _inspect(nodes, document, settings):
    counts = {"headings": 0, "links": 0, "images": 0}
    rebuild = []
    used = set()

    def visit(elements):
        for element in elements:
            yield element
            yield from visit(element.elements)

    styleable = {element.id: element for element in visit(document.elements)
                 if element.el_type != "widget" or element.widget_type in {"heading", "text-editor", "image"}}
    for node, node_id in _walk(nodes):
        type_name = str(node.get("type", ""))
        kind = type_name.rsplit("\\", 1)[-1]
        props = node.get("properties")
        props = props if isinstance(props, dict) else {}
        fields = Oxygen6Parser.content_fields(props)
        text = fields.get("text")
        markup = text if isinstance(text, str) else ""
        if kind in CODE_TYPES:
            markup = code_content(fields)
        inventory = ContentInventory(markup).counts()
        for key, value in inventory.items():
            counts[key] += value
        if markup and (kind == "Heading" or semantic_tag(props) in HEADINGS):
            counts["headings"] += 1
        if kind in {"Link", "Button", "TextLink", "ContainerLink"} and link_details(fields)[0]:
            counts["links"] += 1
        if kind == "Image":
            if image_details(fields)["url"]:
                counts["images"] += 1
            else:
                rebuild.append({"type": "image", "node": node_id, "reason": "Resolve the source image"})
        if type_name.startswith(NATIVE_NAMESPACE) and (kind not in STATIC_TYPES or kind == "ContainerShortcode"):
            rebuild.append({"type": kind, "node": node_id, "reason": "Recreate this Oxygen element"})
        if has_active_markup(markup):
            rebuild.append({"type": "custom-code", "node": node_id,
                            "reason": "Review active markup preserved as escaped source"})
        meta = props.get("meta")
        if isinstance(meta, dict) and meta.get("classes"):
            element = styleable.get(str(node_id))
            conditional = meta.get("classes_conditions")
            conditional = conditional if isinstance(conditional, dict) else {}
            names, missing = [], []
            for identifier in meta["classes"] if isinstance(meta["classes"], list) else [meta["classes"]]:
                if (settings and element and isinstance(identifier, str) and identifier not in conditional
                        and (name := settings.class_name(identifier))):
                    names.append(name)
                    used.add(identifier)
                else:
                    missing.append(identifier)
            if names:
                element.settings["_site_style_class"] = " ".join(dict.fromkeys(names))
            if missing:
                rebuild.append({"type": "selectors", "node": node_id, "ids": missing,
                                "reason": "Recreate the Oxygen selectors for this element"})
        if props.get("design") or (isinstance(meta, dict) and meta.get("classes_conditions")):
            rebuild.append({"type": "design", "node": node_id,
                            "reason": "Review source styling and conditions"})
    return counts, rebuild, used


def _page(data, member, source_id, title, route, *, url="", kind="content", placement=None, settings=None):
    parser = Oxygen6Parser()
    nodes = parser.source_nodes(data)
    document = parser.parse(nodes)
    counts, rebuild, used = _inspect(nodes, document, settings)
    stylesheet, media_queries, style_rebuild = settings.stylesheet(used) if settings else ("", [], [])
    rebuild.extend(style_rebuild)
    if placement is not None:
        rebuild.append({"type": "template-placement", "reason": "Assign this Oxygen template on the destination"})
    return SitePage(
        id=source_id, title=title, kind=kind, member=member, route=route,
        document=document, source_url=url, source_counts=counts, rebuild=rebuild, placement=placement,
        stylesheet=stylesheet, media_queries=media_queries,
    )


def _load_wxr(file, member, settings):
    for i, item in enumerate(read_wxr(file, member), 1):
        meta = post_meta(item)
        raw = meta.get("_oxygen_data")
        if not raw:
            continue
        source_id = item.findtext("{*}post_id", "") or str(i)
        post_type = item.findtext("{*}post_type", "")
        if post_type in {"revision", "attachment"}:
            continue
        title = item.findtext("title", "") or f"Oxygen layout {source_id}"
        slug = slugify(item.findtext("{*}post_name", "") or title) or f"layout-{source_id}"
        url = item.findtext("link", "")
        kind = _TEMPLATE_TYPES.get(post_type, "content")
        placement = None
        if kind == "content":
            permalink = urlsplit(url)
            plain = set(parse_qs(permalink.query)) & {"p", "page_id"}
            route = permalink.path if permalink.path and not plain else f"/{slug}/"
        else:
            route = f"/templates/{kind}/{slug}/"
            placement = {"type": kind}
            if template_settings := meta.get("_oxygen_template_settings"):
                placement["settings"] = json.loads(template_settings)
        page = _page(json.loads(raw), member, source_id, title, route,
                     url=url, kind=kind, placement=placement, settings=settings)
        if page.document.elements:
            yield page


def load_oxygen6_site(path: Path, settings_path=None) -> SiteExport:
    """Accept WordPress WXR, native JSON, or a directory containing the two."""
    extensions = {".xml", ".json"}
    root = path if path.is_dir() else path.parent
    files = sorted(f for f in root.rglob("*") if f.is_file() and f.suffix.lower() in extensions) if path.is_dir() else [path]
    settings = Oxygen6Settings.load(settings_path) if settings_path else None
    pages = []
    for file in files:
        if settings_path and file.resolve() == settings_path.resolve():
            if not path.is_dir():
                raise ValueError("Supply the Oxygen 6 page and settings as separate files")
            continue
        member = file.relative_to(root).as_posix()
        suffix = file.suffix.lower()
        if suffix == ".xml":
            pages.extend(_load_wxr(file, member, settings))
        elif suffix == ".json":
            route = "/" if member in {"index.json", "home.json"} else f"/{Path(member).with_suffix('').as_posix()}/"
            pages.append(_page(json.loads(file.read_text(encoding="utf-8-sig")), member, member, file.stem, route,
                               settings=settings))
        else:
            raise ValueError("Oxygen 6 expects a WordPress WXR export or JSON element tree")
    format_name = "directory" if path.is_dir() else ("wordpress-wxr" if path.suffix.lower() == ".xml" else "oxygen-6-json")
    return SiteExport("oxygen-6", format_name, pages)
