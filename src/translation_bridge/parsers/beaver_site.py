"""Read Beaver Builder layout data and Beaver Themer placement metadata."""

from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from ..site_migration import ContentInventory, SiteExport, SitePage, slugify
from .beaver import BeaverParser, beaver_nodes, node_settings, photo_url, source_url
from .php_serialized import read_php_data
from .wordpress_export import attachment_urls, post_meta, read_wxr


_THEMER_TYPES = {"header", "footer", "singular", "archive", "404", "part"}
_TEMPLATE_TYPES = {"layout", "row", "column", "module"}
_STATIC_MODULES = {"heading", "rich-text", "photo", "button", "html", "separator"}
_PLACEMENT_FIELDS = {
    "_fl_theme_builder_locations": "locations",
    "_fl_theme_builder_exclusions": "exclusions",
    "_fl_theme_builder_user_rules": "user_rules",
    "_fl_theme_builder_logic": "logic",
    "_fl_theme_layout_hook": "hook",
    "_fl_theme_layout_order": "order",
    "_fl_theme_layout_settings": "settings",
}
_BUILDER_SHORTCODE = re.compile(r"\[/?(?:wpbb(?:-if)?|fl_builder_insert_layout)\b[^\]]*\]", re.I)
_SERIALIZED = re.compile(r"^(?:[aOsbid]:|N;)")


class _MarkupCheck(HTMLParser):
    """Identify custom markup that should be displayed as source for review."""

    def __init__(self, markup):
        super().__init__()
        self.active = False
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "iframe", "object", "embed", "svg", "math", "base", "link", "meta", "form"}:
            self.active = True
        for name, value in attrs:
            if name.startswith("on") or name in {"srcdoc", "srcset", "action", "formaction", "ping"}:
                self.active = True
            if name in {"href", "src", "poster", "background"} and value and not source_url(value):
                self.active = True
            if name == "style" and value and re.search(r"[\x5c@()]|\bexpression\b", value, re.I):
                self.active = True


def _decode_meta(value):
    return read_php_data(value.encode("utf-8")) if _SERIALIZED.match(value) else value


def _replace_dynamic_shortcodes(text):
    return _BUILDER_SHORTCODE.sub("(Beaver dynamic field)", text)


def _page(member, source_id, title, route, kind, data, *, url="", media=None, settings=None,
          placement=None, global_template=False):
    nodes = beaver_nodes(data)
    if not nodes:
        raise ValueError(f"No Beaver Builder nodes in {member} ({title})")
    counts = {"headings": 0, "links": 0, "images": 0}
    rebuild = []
    portable = []
    for node in nodes:
        fields = dict(node_settings(node))
        node_id = str(node["node"])
        module = fields.get("type", node.get("type", "module"))
        if node.get("type") == "module":
            if module == "box":
                rebuild.append({"type": "box", "node": node_id, "reason": "Review Box layout and responsive styling"})
            elif module not in _STATIC_MODULES:
                rebuild.append({"type": module, "node": node_id, "reason": "Rebuild this Beaver module"})

            if module == "photo":
                attachment = (media or {}).get(str(fields.get("photo")), {})
                fields["photo_src"] = photo_url(fields) or attachment.get("url", "")
                fields["alt"] = fields.get("alt") or attachment.get("alt", "")
                if fields["photo_src"] or fields.get("photo"):
                    counts["images"] += 1
                if not source_url(fields["photo_src"]):
                    rebuild.append({"type": "media", "node": node_id,
                                    "reason": "Resolve the Beaver photo URL"})
                if fields.get("link_url"):
                    counts["links"] += 1
            if module == "heading" and fields.get("heading"):
                counts["headings"] += 1
            if module in {"heading", "button"} and fields.get("link"):
                counts["links"] += 1

            markup_key = {"html": "html", "rich-text": "text", "icon": "text"}.get(module)
            if markup_key and isinstance(markup := fields.get(markup_key), str):
                for group, count in ContentInventory(markup).counts().items():
                    counts[group] += count
                if _MarkupCheck(markup).active:
                    fields.update(type="html", html=f"<pre>{escape(_replace_dynamic_shortcodes(markup))}</pre>")
                    rebuild.append({"type": "custom-html", "node": node_id,
                                    "reason": "Review active markup preserved as escaped source"})

        connections = fields.get("connections")
        connected = {key: value for key, value in connections.items() if value} if isinstance(connections, dict) else {}
        shortcodes = sorted({
            matched for value in fields.values() if isinstance(value, str)
            for matched in _BUILDER_SHORTCODE.findall(value)
        })
        if connected or shortcodes:
            rebuild.append({"type": "dynamic-fields", "node": node_id, "connections": connected,
                            "shortcodes": shortcodes, "reason": "Reconnect Beaver field sources"})
            fields = {key: _replace_dynamic_shortcodes(val) if isinstance(val, str) else val for key, val in fields.items()}
            for key in ("link", "link_url", "photo_url", "photo_src"):
                if "(Beaver dynamic field)" in str(fields.get(key, "")):
                    fields[key] = ""
        for field, key in (("css", "bb_css_code"), ("js", "bb_js_code")):
            if fields.get(key):
                rebuild.append({"type": field, "node": node_id,
                                "reason": f"Review the node's custom {field.upper()}"})
        if fields.get("visibility_logic") not in (None, "", [], {}, "[]"):
            rebuild.append({"type": "visibility", "node": node_id,
                            "reason": "Recreate the node's visibility rules"})
        if node.get("template_root_node") or (node.get("global") and not node.get("parent")):
            rebuild.append({"type": "global-template", "node": node_id,
                            "source_id": node.get("template_id"), "reason": "Reconnect this shared template"})
        portable.append({**node, "settings": fields})

    if global_template:
        rebuild.append({"type": "global-template", "reason": "Recreate the shared template reference"})
    if placement is not None:
        rebuild.append({"type": "themer-placement", "reason": "Assign the template and recreate its placement rules"})
    if isinstance(settings, dict):
        for field in ("css", "js"):
            if settings.get(field):
                rebuild.append({"type": field, "reason": f"Review the source layout's custom {field.upper()}"})
    document = BeaverParser(portable=True).parse(portable)
    return SitePage(
        id=source_id, title=title, kind=kind, member=member, route=route, document=document,
        source_url=url, source_counts=counts, rebuild=rebuild, placement=placement,
    )


def _load_wxr(path, member):
    items = read_wxr(path, member)
    media = attachment_urls(items)
    for index, item in enumerate(items, 1):
        post_type = item.findtext("{*}post_type", "")
        meta = post_meta(item)
        if post_type not in {"fl-builder-template", "fl-theme-layout"}:
            enabled = meta.get("_fl_builder_enabled")
            if enabled == "0" or (post_type not in {"page", "post"} and enabled not in {"1", "true"}):
                continue
        field = "_fl_builder_data" if meta.get("_fl_builder_data") not in (None, "", "a:0:{}") else "_fl_builder_draft"
        if not meta.get(field) or meta[field] == "a:0:{}":
            continue
        data = _decode_meta(meta[field])
        settings = _decode_meta(meta.get(field + "_settings", ""))
        source_id = item.findtext("{*}post_id", "") or str(index)
        title = item.findtext("title", "") or f"Beaver layout {source_id}"
        slug = slugify(item.findtext("{*}post_name", "") or title) or f"layout-{source_id}"
        url = item.findtext("link", "")
        placement = None
        if post_type == "fl-theme-layout" or meta.get("_fl_theme_layout_type"):
            layout_type = meta.get("_fl_theme_layout_type", "")
            kind = layout_type if layout_type in _THEMER_TYPES else "themer"
            placement = {"type": layout_type or None}
            placement.update({
                key: _decode_meta(meta[field]) for field, key in _PLACEMENT_FIELDS.items()
                if meta.get(field)
            })
            route = f"/templates/{kind}/{slug}/"
        elif post_type == "fl-builder-template":
            category = next(
                (value.get("nicename") for value in item.findall("category")
                 if value.get("domain") == "fl-builder-template-type"), None
            )
            kind = category if category in _TEMPLATE_TYPES else "layout"
            if kind == "layout":
                kind = "template"
            route = f"/templates/{kind}/{slug}/"
        else:
            kind = "content"
            permalink = urlsplit(url)
            plain = set(parse_qs(permalink.query)) & {"p", "page_id"}
            route = permalink.path if permalink.path and not plain else f"/{slug}/"
        yield _page(member, source_id, title, route, kind, data, url=url, media=media,
                    settings=settings, placement=placement,
                    global_template=meta.get("_fl_builder_template_global") in {"1", "true"})


def _load_templates(data, member):
    stem = Path(member).stem
    if beaver_nodes(data):
        slug = slugify(stem) or "layout"
        yield _page(member, member, stem, f"/{slug}/", "content", data)
        return
    if not isinstance(data, dict):
        raise ValueError(f"Expected a Beaver Builder layout registry or template bundle in {member}")
    default_type = next((kind for kind in _THEMER_TYPES if stem == f"templates-{kind}-default"), "")
    for group, records in data.items():
        if group not in _THEMER_TYPES | _TEMPLATE_TYPES:
            continue
        if not isinstance(records, (dict, list)):
            raise ValueError(f"Invalid Beaver template list in {member}")
        for index, record in enumerate(records.values() if isinstance(records, dict) else records, 1):
            if not isinstance(record, dict):
                raise ValueError(f"Invalid Beaver template in {member} ({group} {index})")
            source_id = f"{member}:{group}:{index}"
            title = record.get("name") or f"{stem} {index}"
            layout_type = record.get("layout_type") or (default_type if group == "layout" else group)
            placement = {"type": layout_type} if layout_type in _THEMER_TYPES else None
            kind = layout_type if placement else ("template" if group == "layout" else group)
            slug = slugify(record.get("slug") or title) or str(index)
            route = f"/templates/{kind}/{slug}/"
            yield _page(member, source_id, title, route, kind, record.get("nodes"),
                        settings=record.get("settings"), placement=placement,
                        global_template=record.get("global") in (True, "1"))


def load_beaver_site(path: Path) -> SiteExport:
    """Read native WordPress exports, serialized templates and legacy JSON layouts."""
    extensions = {".xml", ".dat", ".json"}
    root = path if path.is_dir() else path.parent
    files = (sorted(file for file in root.rglob("*") if file.is_file() and file.suffix.lower() in extensions)
             if path.is_dir() else [path])
    pages = []
    for file in files:
        member = file.relative_to(root).as_posix()
        suffix = file.suffix.lower()
        if suffix == ".xml":
            pages.extend(_load_wxr(file, member))
        elif suffix == ".dat":
            pages.extend(_load_templates(read_php_data(file.read_bytes()), member))
        elif suffix == ".json":
            pages.extend(_load_templates(json.loads(file.read_text(encoding="utf-8-sig")), member))
        else:
            raise ValueError("Beaver Builder expects WordPress WXR, native .dat or JSON layouts")
    format_name = "directory" if path.is_dir() else {
        ".xml": "wordpress-wxr", ".dat": "beaver-template-data", ".json": "beaver-json",
    }[path.suffix.lower()]
    return SiteExport("beaver-builder", format_name, pages, issues=[{
        "type": "site-styles",
        "reason": "Review Beaver theme styling, global design settings and responsive overrides on the destination",
    }])
