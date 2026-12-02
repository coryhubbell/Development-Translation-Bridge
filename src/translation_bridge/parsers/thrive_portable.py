"""Convert Thrive's saved HTML to portable elements without its runtime."""

from collections import Counter
from html import escape
import re

from .htmlbase import _classes, _node_text, _TreeBuilder
from .portable_markup import portable_url
from .universal import UniversalDocument, UniversalElement


HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
GROUP_TAGS = {"section", "main", "article", "header", "footer", "aside", "nav", "div"}
INLINE = {"a", "abbr", "b", "br", "cite", "code", "em", "i", "mark", "small", "span", "strong", "sub", "sup", "s", "u"}
RAW_BLOCK = {"blockquote", "details", "dl", "figure", "ol", "pre", "table", "ul"}
SAFE_TAGS = INLINE | RAW_BLOCK | HEADINGS | GROUP_TAGS | {
    "caption", "dd", "dt", "figcaption", "hr", "img", "label", "li", "p", "summary", "tbody", "td", "th", "thead", "tfoot", "tr",
}
SKIP = {"head", "title", "script", "style", "iframe", "object", "embed", "svg", "math", "template"}
BUTTONS = {"tcb-button-block", "thrv_button_shortcode"}
SHORTCODE = re.compile(r"\[/?(?P<name>(?:thrive_|tve_|tva_|tcb[_-])[\w-]*)\b[^\]]*\]", re.I)
WIDTH = re.compile(r"(?:^|;)\s*(?:width|flex-basis|--tcb-col-width)\s*:\s*(\d+(?:\.\d+)?)\s*%", re.I)
LEGACY_WIDTHS = {
    "tve_one_half": 50, "tve_one_third": 100 / 3, "tve_two_third": 200 / 3,
    "tve_one_fourth": 25, "tve_three_fourth": 75,
}


def _text(value):
    return SHORTCODE.sub(
        lambda m: m[0].replace("[", "&#91;").replace("]", "&#93;"), escape(value, quote=False)
    )


def _render(node):
    tag = node.tag
    if tag in SKIP:
        return ""
    if tag == "input":
        return _text(node.attrs.get("placeholder") or "")
    body = "".join(_text(part) if isinstance(part, str) else _render(part) for part in node.parts)
    if tag not in SAFE_TAGS:
        return body
    attrs = {key: node.attrs[key] for key in ("id", "alt", "title", "start", "colspan", "rowspan", "scope")
             if node.attrs.get(key) is not None}
    for key in ("src", "href"):
        if href := portable_url(node.attrs.get(key)):
            attrs[key] = href
    if tag == "img" and "src" not in attrs:
        return ""
    if tag == "a" and node.attrs.get("target") == "_blank" and "href" in attrs:
        attrs.update(target="_blank", rel="noopener")
    if tag == "img":
        attrs.setdefault("alt", "")
    attr_string = "".join(f' {key}="{escape(value, quote=True)}"' for key, value in attrs.items())
    return f"<{tag}{attr_string}>" if tag in {"br", "hr", "img"} else f"<{tag}{attr_string}>{body}</{tag}>"


def _descendants(node):
    for child in node.children:
        yield child
        yield from _descendants(child)


def _widget(kind, settings):
    return UniversalElement("", "widget", kind, settings)


def _html(markup):
    return _widget("html", {"html": markup})


def _image(node):
    href = portable_url(node.attrs.get("src"))
    if not href:
        return None
    return _widget("image", {"image": {"url": href, "alt": node.attrs.get("alt") or ""}})


def _button(node):
    links = [el for el in _descendants(node) if el.tag == "a"]
    if len(links) != 1:
        return None
    link = links[0]
    if any(el.tag == "img" for el in _descendants(link)):
        return _html(_render(link))
    title = _node_text(link)
    if not title:
        return _html(_render(link))
    href = portable_url(link.attrs.get("href"))
    if not href:
        return _widget("text-editor", {"editor": f"<p>{_text(title)}</p>"})
    return _widget("button", {
        "text": title, "link": {"url": href, "is_external": link.attrs.get("target") == "_blank"},
        "background_color": "#0d6efd", "button_text_color": "#ffffff",
    })


def _column_width(node):
    match = WIDTH.search(node.attrs.get("style") or "")
    if match and 0 < float(match[1]) <= 100:
        return float(match[1])
    return next((LEGACY_WIDTHS[c] for c in _classes(node) if c in LEGACY_WIDTHS), None)


def _walk(node, is_inner=False):
    tag, classes = node.tag, set(_classes(node))
    if tag in SKIP:
        return None
    if BUTTONS & classes:
        button = _button(node)
        if button is not None:
            return button
    if tag in HEADINGS:
        if node.children or SHORTCODE.search(node.text):
            return _html(_render(node))
        settings = {"title": _node_text(node), "header_size": tag}
        if node.attrs.get("id"):
            settings["_element_id"] = node.attrs["id"]
        return _widget("heading", settings) if settings["title"] else None
    if tag == "img":
        return _image(node)
    if tag == "span" and len(node.children) == 1 and node.children[0].tag == "img" and not node.text.strip():
        return _image(node.children[0])
    if tag == "hr" or "tve-divider" in classes:
        return _widget("divider", {})
    if tag == "p" and (node.children or node.text.strip()):
        return _widget("text-editor", {"editor": _render(node)})
    if tag in RAW_BLOCK or tag in INLINE or tag == "form":
        markup = _render(node)
        return _html(markup) if markup.strip() else None
    if "tve_image_caption" in classes and any(el.tag in {"a", "figcaption"} for el in _descendants(node)):
        return _html(_render(node))
    children = _children(node, True)
    if not children:
        return None
    settings = {}
    if node.attrs.get("id"):
        settings["_element_id"] = node.attrs["id"]
    if "tcb-flex-col" in classes or "tve_colm" in classes:
        if (width := _column_width(node)) is not None:
            settings["_column_size"] = width
        return UniversalElement("", "column", settings=settings, elements=children, is_inner=is_inner)
    if children and all(child.el_type == "column" for child in children):
        settings["_layout_grid"] = True
        for child in children:
            child.settings.setdefault("_column_size", 100 / len(children))
    if tag in GROUP_TAGS - {"div"}:
        settings["_semantic_tag"] = tag
    elif "tve_lp_header" in classes:
        settings["_semantic_tag"] = "header"
    elif "tve_lp_footer" in classes:
        settings["_semantic_tag"] = "footer"
    return UniversalElement("", "container", settings=settings, elements=children, is_inner=is_inner)


def _children(node, is_inner):
    children = []
    for part in node.parts:
        if isinstance(part, str):
            if part.strip():
                children.append(_widget("text-editor", {"editor": f"<p>{_text(part.strip())}</p>"}))
        elif (child := _walk(part, is_inner)) is not None:
            children.append(child)
    return children


def parse_portable_thrive(content: str) -> tuple[UniversalDocument, Counter]:
    builder = _TreeBuilder()
    builder.feed(content)
    builder.close()
    roots = _children(builder.root, False)
    rebuild = Counter()
    for node in _descendants(builder.root):
        classes = set(_classes(node))
        if node.tag in {"script", "iframe", "object", "embed"}:
            rebuild["custom-code"] += 1
        if node.tag == "form" or classes & {"thrv_lead_generation", "thrv_lead_generation_container"}:
            rebuild["lead-form"] += 1
        if classes & {"thrv_social", "thrv_countdown_timer", "thrv_post_grid", "thrv_custom_menu", "tcb-post-list"}:
            rebuild["builder-widget"] += 1
        if node.attrs.get("data-tcb-events"):
            rebuild["element-event"] += 1
        if node.attrs.get("data-tcb-conditional-display") or node.attrs.get("data-tcb-visibility"):
            rebuild["conditional-display"] += 1
    rebuild.update(match["name"] for match in SHORTCODE.finditer(content))
    return UniversalDocument(elements=roots, meta={"source_framework": "thrive"}), rebuild
