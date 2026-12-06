"""
Translation Bridge v4 - Beaver Builder JSON Source Parser.

Parses Beaver Builder's flat node registry into the universal element shape.
Nodes are keyed (or listed) with ``{node, type, parent, position, settings}``;
hierarchy is Row > Column-Group > Column > Module via ``parent`` ids sorted
by ``position``.
"""

from __future__ import annotations

from hashlib import sha256
from html import escape
import json
import re
from typing import Any, Dict, List, Optional, Union

from translation_bridge.parsers.portable_markup import portable_url
from translation_bridge.parsers.universal import (
    UniversalDocument,
    UniversalElement,
    analyze_document,
    extract_document_content,
)
from translation_bridge.transforms.registry import ParserRegistry

_HEADING_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6")

_STRUCTURAL_TYPES = {
    "row": "section",
    "column-group": "container",
    "column": "column",
}

# Site-wide breakpoint options are stored separately from native page and template exports.
_PADDING_BREAKPOINTS = (("", 0), ("_large", 1200), ("_medium", 992), ("_responsive", 768))
_PADDING_SIDES = ("top", "right", "bottom", "left")
_PADDING_NUMBER = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")
_PADDING_UNITS = {"px", "em", "rem", "%", "vw", "vh"}

_MODULE_TYPES = {
    "heading": "heading",
    "rich-text": "text-editor",
    "photo": "image",
    "button": "button",
    "html": "html",
    "separator": "divider",
    "icon": "icon",
    "icon-group": "icon-list",
    "gallery": "image-gallery",
    "video": "video",
    "audio": "audio",
    "map": "google_maps",
    "slideshow": "slides",
    "slider": "slides",
    "content-slider": "slides",
    "testimonials": "testimonial",
    "callout": "call-to-action",
    "cta": "call-to-action",
    "contact-form": "form",
    "subscribe-form": "form",
    "login-form": "form",
    "menu": "nav",
    "accordion": "accordion",
    "tabs": "tabs",
    "pricing-table": "price-table",
    "countdown": "countdown",
    "number-counter": "counter",
    "posts": "posts",
}


def beaver_nodes(data):
    if isinstance(data, dict):
        data = data.values()
    elif not isinstance(data, list):
        return []
    return [node for node in data if isinstance(node, dict) and node.get("node")]


def node_settings(node):
    settings = node.get("settings")
    return settings if isinstance(settings, dict) else {}


def photo_url(settings):
    if settings.get("photo_source") == "url":
        return settings.get("photo_url") or settings.get("photo_src", "")
    return settings.get("photo_src") or settings.get("photo_url", "")


def padding_style(settings):
    """Return a scoped stylesheet for portable row and column padding."""
    rules = []
    unsupported = []
    for suffix, width in _PADDING_BREAKPOINTS:
        unit = settings.get(f"padding{suffix}_unit", "px")
        declarations = []
        for side in _PADDING_SIDES:
            field = f"padding_{side}{suffix}"
            value = settings.get(field)
            if value is None or value == "":
                continue
            value = str(value).strip()
            if isinstance(unit, str) and unit in _PADDING_UNITS and _PADDING_NUMBER.fullmatch(value):
                declarations.append(f"padding-{side}:{value}{unit}")
            else:
                unsupported.append(field)
        if declarations:
            rules.append((width, ";".join(declarations)))
    if not rules:
        return "", {}, unsupported

    signature = "\n".join(f"{width}:{body}" for width, body in rules)
    scope = "devtb-beaver-padding-" + sha256(signature.encode()).hexdigest()[:16]
    stylesheet = {}
    for width, body in rules:
        query = f"(max-width: {width}px)" if width else ""
        rule = f".{scope}{{{body}}}"
        stylesheet[query] = f"@media {query}{{{rule}}}" if query else rule
    return scope, stylesheet, unsupported


def _linked_html(content, href, target="", nofollow=""):
    external = ' target="_blank"' if target == "_blank" else ""
    rel = " ".join(filter(None, ("noopener" if external else "", "nofollow" if nofollow == "yes" else "")))
    rel_attr = f' rel="{rel}"' if rel else ""
    return f'<a href="{escape(href)}"{external}{rel_attr}>{content}</a>'


@ParserRegistry.register(
    name="beaver_parser",
    framework="beaver-builder",
    description="Beaver Builder flat node-registry parser",
    version="4.11.0",
    file_extensions=[".json"],
)
class BeaverParser:
    """Parse Beaver Builder JSON into a UniversalDocument."""

    def __init__(self, portable=False):
        self.portable = portable

    def parse_file(self, file_path: str) -> UniversalDocument:
        with open(file_path, "r", encoding="utf-8") as handle:
            return self.parse(json.load(handle))

    def parse(self, data: Union[str, Dict[str, Any], List[Any]]) -> UniversalDocument:
        if isinstance(data, str):
            data = json.loads(data)

        nodes = beaver_nodes(data)

        by_parent: Dict[str, List[Dict[str, Any]]] = {}
        for node in nodes:
            by_parent.setdefault(str(node.get("parent") or ""), []).append(node)
        for children in by_parent.values():
            children.sort(key=lambda n: float(n.get("position") or 0))

        roots = [
            el
            for node in by_parent.get("", [])
            if (el := self._parse_node(node, by_parent, False))
        ]
        return UniversalDocument(elements=roots, meta={"source_framework": "beaver-builder"})

    def _parse_node(
        self, node: Dict[str, Any], by_parent: Dict[str, List[Dict[str, Any]]], is_inner: bool
    ) -> Optional[UniversalElement]:
        node_type = str(node.get("type", ""))
        settings = node_settings(node)
        node_id = str(node.get("node", ""))
        module_type = str(settings.get("type", node_type))
        children = by_parent.get(node_id, [])
        structural = _STRUCTURAL_TYPES.get(node_type)
        if self.portable and module_type == "box":
            structural = "container"

        if structural:
            element = UniversalElement(
                id=node_id,
                el_type=structural,
                settings={},
                is_inner=is_inner,
            )
            if self.portable and node_type == "column-group":
                element.settings["_layout_grid"] = True
            if self.portable and node_type in {"row", "column"}:
                scope, _, _ = padding_style(settings)
                if scope:
                    element.settings["_site_style_class"] = scope
            if node_type == "column":
                try:
                    size = float(settings.get("size", 100))
                except (TypeError, ValueError):
                    size = 100
                if 0 < size < 100:
                    element.settings["_column_size"] = size
        else:
            widget_type = _MODULE_TYPES.get(module_type, "text-editor")
            if self.portable:
                widget_type, widget_settings = self._portable_widget(module_type, widget_type, settings)
            else:
                widget_settings = self._widget_settings(widget_type, settings)
            element = UniversalElement(
                id=node_id,
                el_type="widget",
                widget_type=widget_type,
                settings=widget_settings,
                is_inner=is_inner,
            )

        if self.portable and children and element.el_type == "widget":
            element = UniversalElement(
                id=node_id, el_type="container", elements=[element], is_inner=is_inner,
            )
        for child in children:
            child_el = self._parse_node(child, by_parent, True)
            if child_el:
                element.elements.append(child_el)
        return element

    def _portable_widget(self, module, widget, settings):
        if module in {"rich-text", "icon"}:
            return "text-editor", {"editor": str(settings.get("text") or "")}
        if module == "heading":
            if link := portable_url(settings.get("link")):
                tag = settings.get("tag")
                tag = tag if tag in _HEADING_TAGS else "h2"
                title = escape(str(settings.get("heading", "")))
                body = _linked_html(title, link, settings.get("link_target"), settings.get("link_nofollow"))
                return "html", {"html": f"<{tag}>{body}</{tag}>"}
        if module == "photo":
            url = portable_url(photo_url(settings))
            if url and (link := portable_url(settings.get("link_url"))):
                alt = escape(str(settings.get("alt", "")))
                body = f'<img src="{escape(url)}" alt="{alt}" class="img-fluid">'
                body = _linked_html(body, link, settings.get("link_url_target"), settings.get("link_url_nofollow"))
                return "html", {"html": body}
            if not url:
                return self._placeholder(module, "Photo URL missing")
            return widget, {"image": {"url": url, "alt": str(settings.get("alt", ""))}}
        if module == "button":
            settings = {**settings, "link": portable_url(settings.get("link"))}
        if module not in {"heading", "photo", "button", "separator", "html"}:
            text = " ".join(
                settings[key] for key in ("heading", "title", "text", "content", "description")
                if isinstance(settings.get(key), str) and settings[key].strip()
            )
            return self._placeholder(module, text)
        return widget, self._widget_settings(widget, settings)

    @staticmethod
    def _placeholder(module, body):
        label = escape(str(module))
        text = escape(str(body))
        return "html", {"html": f'<div class="devtb-unconverted" data-devtb-source="beaver-builder:{label}">{text}</div>'}

    def _widget_settings(self, widget_type: str, settings: Dict[str, Any]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}

        if widget_type == "heading":
            out["title"] = str(settings.get("heading", ""))
            tag = str(settings.get("tag", "h2"))
            out["header_size"] = tag if tag in _HEADING_TAGS else "h2"
        elif widget_type == "text-editor":
            out["editor"] = re.sub(r"<[^>]+>", "", str(settings.get("text", ""))).strip()
        elif widget_type == "button":
            out["text"] = str(settings.get("text", ""))
            if settings.get("link"):
                out["link"] = {"url": str(settings["link"])}
                if str(settings.get("link_target", "")) == "_blank":
                    out["link"]["is_external"] = "on"
        elif widget_type == "image":
            out["image"] = {"url": str(settings.get("photo_src", settings.get("photo_url", "")))}
            if settings.get("alt"):
                out["image"]["alt"] = str(settings["alt"])
        elif widget_type == "html":
            out["html"] = str(settings.get("html", ""))
        elif widget_type == "testimonial":
            testimonials = settings.get("testimonials")
            first = testimonials[0] if isinstance(testimonials, list) and testimonials else {}
            if isinstance(first, dict):
                out["testimonial_content"] = str(first.get("testimonial", settings.get("text", "")))
            else:
                out["testimonial_content"] = str(settings.get("text", ""))
        elif widget_type == "call-to-action":
            out["title"] = str(settings.get("title", settings.get("heading", "")))
            out["description"] = str(settings.get("text", ""))
            if settings.get("btn_text"):
                out["button_text"] = str(settings["btn_text"])
        elif widget_type == "counter":
            out["title"] = str(settings.get("before_number_text", settings.get("text", "")))
            out["ending_number"] = str(settings.get("number", ""))
        elif settings.get("text"):
            out["text"] = str(settings["text"])

        return out

    # CLI surface -------------------------------------------------------

    def extract_content(self, doc: UniversalDocument) -> Dict[str, List[str]]:
        return extract_document_content(doc)

    def analyze(self, doc: UniversalDocument) -> Dict[str, Any]:
        return analyze_document(doc)

    def get_framework(self) -> str:
        return "beaver-builder"
