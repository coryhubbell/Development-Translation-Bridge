"""
Translation Bridge v4 - DIVI 5 Block-Markup Source Parser.

Parses DIVI 5's ``wp:divi/*`` block markup into the universal element shape,
mirroring the verified format (v4.4.0): content lives in the TOP-LEVEL
``content`` attribute group with responsive ``{"desktop": {"value": ...}}``
wrappers (states nested inside breakpoints; ``value`` is the default state),
HTML unicode-escaped inside attrs (handled transparently by JSON decoding).

Tablet/phone breakpoints and hover states canonicalize into the shared
responsive model via ``divi5_wrapper_to_canonical``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from translation_bridge.parsers.blocks import parse_block_markup, strip_tags
from translation_bridge.parsers.divi_portability import (
    read_divi_layout,
    render_contact_form,
    resolve_divi_variables,
)
from translation_bridge.parsers.universal import (
    UniversalDocument,
    UniversalElement,
    analyze_document,
    extract_document_content,
)
from translation_bridge.responsive import divi5_wrapper_to_canonical
from translation_bridge.transforms.registry import ParserRegistry


_CONTAINER_TYPES = {
    "section": "section",
    "row": "container",
    "column": "column",
    "placeholder": "container",
    "group": "container",
}

_WIDGET_TYPES = {
    "text": "text-editor",
    "heading": "heading",
    "button": "button",
    "image": "image",
    "video": "video",
    "audio": "audio",
    "gallery": "gallery",
    "divider": "divider",
    "blurb": "icon-box",
    "testimonial": "testimonial",
    "accordion": "accordion",
    "accordion-item": "accordion",
    "tabs": "tabs",
    "tab": "tabs",
    "slider": "slides",
    "slide": "slides",
    "code": "html",
    "pricing-table": "price-table",
    "counter": "counter",
    "progress": "progress",
    "social-media": "social-icons",
    "cta": "call-to-action",
    "menu": "nav",
    "icon": "icon",
    "map": "google_maps",
    "countdown": "countdown",
}


def _desktop_value(wrapper: Any) -> Any:
    """Resolve a Divi 5 responsive wrapper without stringifying structured values."""
    if isinstance(wrapper, dict):
        desktop = wrapper.get("desktop")
        if isinstance(desktop, dict) and "value" in desktop:
            return desktop["value"]
        return wrapper.get("value", "")
    return "" if wrapper is None else wrapper


def _native_value(attrs: dict, *path: str) -> Any:
    wrapper = attrs
    for key in path:
        if not isinstance(wrapper, dict):
            return ""
        wrapper = wrapper.get(key)
    return _desktop_value(wrapper)


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


@ParserRegistry.register(
    name="divi5_parser",
    framework="divi5",
    description="DIVI 5 wp:divi/* block-markup parser (verified format)",
    version="4.10.0",
    file_extensions=[".html", ".txt", ".json"],
)
class Divi5Parser:
    """Parse DIVI 5 block markup into a UniversalDocument."""

    def parse_file(self, file_path: str) -> UniversalDocument:
        with open(file_path, "r", encoding="utf-8") as handle:
            return self.parse(handle.read())

    def parse(self, content: Union[str, List[str]]) -> UniversalDocument:
        content, variables = read_divi_layout(content)
        return self.parse_blocks(parse_block_markup(content), variables) if content.strip() else UniversalDocument()

    def parse_blocks(self, blocks: list[dict], variables: dict[str, str]) -> UniversalDocument:
        roots = [
            el
            for block in blocks
            if (el := self._parse_block(block, False, variables))
        ]
        return UniversalDocument(elements=roots, meta={"source_framework": "divi5"})

    def _parse_block(
        self, block: Dict[str, Any], is_inner: bool, variables: dict[str, str]
    ) -> Optional[UniversalElement]:
        name = block.get("blockName") or ""
        if not name.startswith("divi/"):
            # Recurse defensively through non-divi wrappers.
            for inner in block.get("innerBlocks", []):
                element = self._parse_block(inner, is_inner, variables)
                if element:
                    return element
            return None

        local = name[len("divi/") :]
        attrs = block.get("attrs") if isinstance(block.get("attrs"), dict) else {}
        portable = block.get("portable")
        if portable and portable.get("widget_type") == "html":
            return UniversalElement(id="", widget_type="html", settings={"html": portable["html"]})
        if variables:
            attrs = resolve_divi_variables(attrs, variables)
        if local == "contact-form":
            labels = []
            for child in block.get("innerBlocks", []):
                if child.get("blockName") != "divi/contact-field":
                    continue
                field = child.get("attrs") or {}
                label = _native_value(field, "fieldItem", "innerContent") or _native_value(
                    field, "fieldItem", "advanced", "id"
                )
                label = _text(resolve_divi_variables(label, variables))
                if label:
                    labels.append(label)
            button = _native_value(attrs, "button", "innerContent")
            submit = _text(button.get("text")) if isinstance(button, dict) else ""
            return UniversalElement(
                id="", el_type="widget", widget_type="html", is_inner=is_inner,
                settings={"html": render_contact_form(labels, submit)},
            )

        content_group = attrs.get("content") if isinstance(attrs.get("content"), dict) else {}
        # Legacy proxy shape fallback: module.content.
        if not content_group:
            module = attrs.get("module") if isinstance(attrs.get("module"), dict) else {}
            content_group = module.get("content") if isinstance(module.get("content"), dict) else {}

        responsive = self._canonicalize_fields(content_group)

        if local in _CONTAINER_TYPES:
            element = UniversalElement(
                id="",
                el_type=_CONTAINER_TYPES[local],
                settings={},
                is_inner=is_inner,
                responsive=responsive,
            )
        else:
            widget_type = _WIDGET_TYPES.get(local, "text-editor")
            element = UniversalElement(
                id="",
                el_type="widget",
                widget_type=widget_type,
                settings=self._widget_settings(widget_type, content_group, attrs, block),
                is_inner=is_inner,
                responsive=responsive,
            )

        for inner in block.get("innerBlocks", []):
            child = self._parse_block(inner, True, variables)
            if child:
                element.elements.append(child)

        if portable:
            element.settings.update(portable.get("settings", {}))
        return element

    def _canonicalize_fields(self, content_group: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        fields = {}
        for field, wrapper in content_group.items():
            canonical = divi5_wrapper_to_canonical(wrapper)
            if canonical is not None:
                fields[str(field)] = canonical
        return {"fields": fields} if fields else None

    def _widget_settings(
        self, widget_type: str, content_group: Dict[str, Any], attrs: dict, block: dict
    ) -> Dict[str, Any]:
        out: Dict[str, Any] = {}

        if widget_type == "heading":
            native_title = _native_value(attrs, "title", "innerContent")
            out["title"] = _text(
                native_title or _desktop_value(content_group.get("text", content_group.get("title")))
            )
            font = _native_value(attrs, "title", "decoration", "font", "font")
            native_level = font.get("headingLevel") if isinstance(font, dict) else ""
            level = _text(native_level or _desktop_value(content_group.get("level", content_group.get("tag"))))
            out["header_size"] = level if level in ("h1", "h2", "h3", "h4", "h5", "h6") else "h2"
        elif widget_type == "text-editor":
            text = _text(_desktop_value(content_group.get("innerContent")))
            out["editor"] = text or strip_tags(block.get("innerHTML", ""))
        elif widget_type == "button":
            native = _native_value(attrs, "button", "innerContent")
            native = native if isinstance(native, dict) else {}
            out["text"] = _text(native.get("text") or _desktop_value(content_group.get("text")))
            url = _text(native.get("url") or _desktop_value(content_group.get("url")))
            new_window = native.get("urlNewWindow") or _desktop_value(content_group.get("urlNewWindow"))
            if url:
                out["link"] = {"url": url}
                if new_window in (True, "on", "_blank"):
                    out["link"]["is_external"] = "on"
        elif widget_type == "image":
            native = _native_value(attrs, "image", "innerContent")
            native = native if isinstance(native, dict) else {}
            out["image"] = {
                "url": _text(native.get("src") or _desktop_value(content_group.get("src")))
            }
            alt = _text(native.get("alt") or _desktop_value(content_group.get("alt")))
            if alt:
                out["image"]["alt"] = alt
        elif widget_type == "icon-box":
            title = _native_value(attrs, "title", "innerContent")
            out["title_text"] = _text(title.get("text") if isinstance(title, dict) else title)
            out["description_text"] = _text(
                _desktop_value(content_group.get("innerContent", content_group.get("text")))
            )
        elif widget_type == "video":
            video = _native_value(attrs, "video", "innerContent")
            out["youtube_url"] = _text(
                (video.get("src") if isinstance(video, dict) else "")
                or _desktop_value(content_group.get("src"))
            )
        elif widget_type == "html":
            out["html"] = _text(_desktop_value(
                content_group.get("code", content_group.get("html", content_group.get("innerContent")))
            ))
        else:
            text = _text(_desktop_value(content_group.get("text")))
            if text:
                out["text"] = text

        return out

    # ------------------------------------------------------------------
    # CLI surface
    # ------------------------------------------------------------------

    def extract_content(self, doc: UniversalDocument) -> Dict[str, List[str]]:
        return extract_document_content(doc)

    def analyze(self, doc: UniversalDocument) -> Dict[str, Any]:
        return analyze_document(doc)

    def get_framework(self) -> str:
        return "divi5"
