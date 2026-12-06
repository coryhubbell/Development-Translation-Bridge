"""
Translation Bridge v4 - Kadence Blocks Source Parser.

Parses Kadence Blocks markup (``kadence/*`` blocks with ``core/*``
fallthrough) into the universal element shape. Extends the Gutenberg parser:
core blocks are handled identically; ``kadence/*`` blocks add row layouts,
advanced headings/buttons, info boxes, spacers, and icons.
"""

from __future__ import annotations

from hashlib import sha256
import re
from typing import Any, Dict, List, Optional

from translation_bridge.parsers.blocks import strip_tags
from translation_bridge.parsers.gutenberg import GutenbergParser
from translation_bridge.parsers.universal import UniversalDocument, UniversalElement
from translation_bridge.transforms.registry import ParserRegistry

_BTN_TEXT_RE = re.compile(r'<span[^>]*class="[^"]*kt-btn-text[^"]*"[^>]*>(.*?)</span>', re.S)
_INFOBOX_TEXT_RE = re.compile(
    r'<div[^>]*class="[^"]*kt-blocks-info-box-text[^"]*"[^>]*>(.*?)</div>', re.S
)
_HEADING_RE = re.compile(r"<h([1-6])[^>]*>(.*?)</h[1-6]>", re.S)
_HREF_RE = re.compile(r'href="([^"]*)"')


_ALIGNMENTS = ("left", "center", "right", "justify", "start", "end")
_HEADING_BREAKPOINTS = (
    ("align", "desktop", ""),
    ("tabletAlign", "tablet", "(max-width: 1024px)"),
    ("mobileAlign", "mobile", "(max-width: 767px)"),
)
_SOLID_COLOR = re.compile(
    r"#[0-9a-f]{3,4}|#[0-9a-f]{6}|#[0-9a-f]{8}|transparent|"
    r"(?:rgba?|hsla?)\(\s*[-.0-9]+%?(?:[\s,/]+[-.0-9]+%?){2,3}\s*\)", re.I,
)


def _solid_color(value: Any, default: str) -> str:
    color = value.strip().lower() if isinstance(value, str) else ""
    return color if _SOLID_COLOR.fullmatch(color) else default


def portable_styles(block: dict) -> list[tuple[str, str, str]]:
    """Return class, media query, and scoped CSS for exported Kadence styles."""
    name = block.get("blockName")
    attrs = block.get("attrs") if isinstance(block.get("attrs"), dict) else {}
    if name == "kadence/advancedheading":
        rules = []
        for field, device, query in _HEADING_BREAKPOINTS:
            align = attrs.get(field)
            if align not in _ALIGNMENTS:
                continue
            css_class = f"devtb-kadence-heading-{device}-{align}"
            selector = f".{css_class}"
            # Mobile wins over tablet even when multiple previews share a stylesheet.
            if device == "mobile":
                selector += f".{css_class}"
            priority = "!important" if query else ""
            rule = f"{selector}{{text-align:{align}{priority}}}"
            rules.append((css_class, query, f"@media {query}{{{rule}}}" if query else rule))
        return rules
    if name == "kadence/singlebtn" or (name == "kadence/advancedbtn" and not block.get("innerBlocks")):
        # Kadence's baseline button tokens apply when the export omits colors.
        background = _solid_color(attrs.get("background"), "#3633e1")
        foreground = _solid_color(attrs.get("color"), "#ffffff")
        signature = sha256(f"{background}\0{foreground}".encode()).hexdigest()[:16]
        css_class = f"devtb-kadence-button-{signature}"
        selector = f".{css_class},.{css_class} .wp-block-button__link"
        return [(css_class, "", f"{selector}{{background-color:{background};color:{foreground}}}")]
    return []


@ParserRegistry.register(
    name="kadence_parser",
    framework="kadence",
    description="Kadence Blocks markup parser (kadence/* + core/* fallthrough)",
    version="4.11.0",
    file_extensions=[".html", ".txt"],
)
class KadenceParser(GutenbergParser):
    """Parse Kadence Blocks markup into a UniversalDocument."""

    def __init__(self, *, portable: bool = False):
        self.portable = portable

    def _widget_for(self, name, attrs, inner_html, block):
        widget = super()._widget_for(name, attrs, inner_html, block)
        if name == "core/paragraph":
            widget.settings["_html_tag"] = "p"
        return widget

    def parse(self, content) -> UniversalDocument:
        doc = super().parse(content)
        doc.meta["source_framework"] = "kadence"
        return doc

    def _parse_block(self, block: Dict[str, Any], is_inner: bool) -> Optional[UniversalElement]:
        name = block.get("blockName") or ""
        if not name.startswith("kadence/"):
            return super()._parse_block(block, is_inner)

        local = name[len("kadence/") :]
        attrs = block.get("attrs") if isinstance(block.get("attrs"), dict) else {}
        inner_html = block.get("innerHTML", "")

        inner_blocks = block.get("innerBlocks", [])
        if local in ("rowlayout", "column", "section") or (local == "advancedbtn" and inner_blocks):
            element = UniversalElement(
                id=str(attrs.get("uniqueID", "")),
                el_type="section" if local == "rowlayout" and not is_inner else (
                    "column" if local == "column" else "container"
                ),
                settings={},
                is_inner=is_inner,
            )
            for inner in inner_blocks:
                child = self._parse_block(inner, True)
                if child:
                    element.elements.append(child)
            return element

        settings: Dict[str, Any] = {}
        widget_type = "html"

        if local == "advancedheading":
            widget_type = "heading"
            match = _HEADING_RE.search(inner_html)
            settings["title"] = strip_tags(match.group(2)) if match else strip_tags(inner_html)
            level = attrs.get("level") or (match.group(1) if match else 2)
            settings["header_size"] = f"h{level}"
        elif local in ("advancedbtn", "singlebtn"):
            widget_type = "button"
            match = _BTN_TEXT_RE.search(inner_html)
            label = attrs.get("text") or (match.group(1) if match else inner_html)
            settings["text"] = strip_tags(label)
            href = attrs.get("link") or (
                _HREF_RE.search(inner_html).group(1) if _HREF_RE.search(inner_html) else ""
            )
            if href:
                settings["link"] = {"url": href}
                if attrs.get("target") == "_blank":
                    settings["link"]["is_external"] = "on"
        elif local == "infobox":
            widget_type = "icon-box"
            match = _INFOBOX_TEXT_RE.search(inner_html)
            settings["title_text"] = str(attrs.get("title", ""))
            settings["description_text"] = (
                strip_tags(match.group(1)) if match else strip_tags(inner_html)
            )
        elif local == "spacer":
            widget_type = "spacer"
        elif local == "icon":
            widget_type = "icon"
        elif local in ("tabs", "accordion"):
            widget_type = local
        else:
            settings["html"] = inner_html
            if not inner_html and not block.get("innerBlocks"):
                return None

        if self.portable and (styles := portable_styles(block)):
            settings["_site_style_class"] = " ".join(css_class for css_class, _, _ in styles)

        element = UniversalElement(
            id=str(attrs.get("uniqueID", "")),
            el_type="widget",
            widget_type=widget_type,
            settings=settings,
            is_inner=is_inner,
        )
        for inner in block.get("innerBlocks", []):
            child = self._parse_block(inner, True)
            if child:
                element.elements.append(child)
        return element

    def get_framework(self) -> str:
        return "kadence"
