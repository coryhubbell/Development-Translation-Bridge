"""Normalize native OxygenElements nodes for the shared converters."""

from html import escape, unescape
import re

from .portable_markup import has_active_markup, portable_url
from .universal import UniversalElement


NATIVE_NAMESPACE = "OxygenElements\\"
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
GROUP_TAGS = {"section", "article", "main", "aside", "header", "footer", "nav", "div"}
HTML_CONTAINERS = {
    "address", "blockquote", "details", "dl", "dt", "dd", "figure", "figcaption",
    "li", "ol", "summary", "table", "tbody", "td", "th", "thead", "tr", "ul",
}
_BLOCK_MARKUP = re.compile(r"<\s*(?:p|div|section|blockquote|ul|ol|li|h[1-6]|table|pre|figure|dl|article)\b", re.I)
CODE_TYPES = {"Code", "CodeBlock", "CssCode", "HtmlCode", "JavaScriptCode", "PhpCode"}
CONTAINERS = {"Container", "ContainerLink", "ContainerShortcode"}
TEXT_TYPES = {"Text", "Heading", "RichText", "Paragraph", "TextLink"}
STATIC_TYPES = CONTAINERS | TEXT_TYPES | {"Image", "HtmlCode"}


def node_data(node):
    return node["data"] if isinstance(node.get("data"), dict) else node


def _advanced_settings(properties):
    settings = properties.get("settings")
    advanced = settings.get("advanced") if isinstance(settings, dict) else None
    return advanced if isinstance(advanced, dict) else {}


def semantic_tag(properties):
    tag = _advanced_settings(properties).get("tag", "")
    return tag.lower() if isinstance(tag, str) else ""


def link_details(flat):
    link = flat.get("link") or flat.get("url")
    if isinstance(link, dict):
        href = link.get("url", "")
        external = link.get("target") == "_blank"
    else:
        href = link
        external = False
    return portable_url(href), external or flat.get("open_in_new_tab") in (True, "true", "1")


def image_details(flat):
    image = flat.get("image")
    image = image if isinstance(image, dict) else flat
    media = image.get("media")
    media = media if isinstance(media, dict) else {}
    url = image.get("url") or media.get("url") or flat.get("src", "")
    mode = image.get("alt_when_from_url") or image.get("alt")
    alt = "" if mode == "decorative" else (
        image.get("custom_alt_when_from_url") or image.get("custom_alt")
        or media.get("alt") or media.get("alt_text")
        or (mode if isinstance(mode, str) and mode not in {"custom", "from_media_library"} else "")
    )
    return {"url": portable_url(url), "alt": str(alt or "")}


def _anchor(markup, href, external):
    if not href:
        return markup
    flags = ' target="_blank" rel="noopener"' if external else ""
    return f'<a href="{escape(href)}"{flags}>{markup}</a>'


def _static_html(element):
    settings = element.settings
    widget = element.widget_type
    anchor = f' id="{escape(settings["_element_id"])}"' if settings.get("_element_id") else ""
    if widget == "heading":
        tag = settings["header_size"]
        return f'<{tag}{anchor}>{escape(settings["title"])}</{tag}>'
    if widget == "image":
        image = settings["image"]
        return f'<img src="{escape(image["url"])}" alt="{escape(image["alt"])}">'
    if widget == "html":
        return settings["html"]
    if widget == "text-editor":
        text = settings["editor"]
        return text if re.match(r"^\s*<(?:p|ul|ol|h[1-6]|div)\b", text, re.I) else f"<p>{text}</p>"
    if widget:
        return escape(str(settings.get("text", "")))
    tag = settings.get("_semantic_tag", "div")
    body = "".join(_static_html(child) for child in element.elements)
    return f"<{tag}{anchor}>{body}</{tag}>"


def _marker(local, text):
    return f'<div class="devtb-unconverted" data-devtb-source="oxygen-6:{escape(local)}">{escape(text)}</div>'


def code_content(flat):
    keys = ("html", "html_code", "code", "php_code", "css", "css_code", "js", "js_code", "javascript")
    return "\n".join(value for key in keys if isinstance(value := flat.get(key), str))


def parse_native_node(local, properties, flat, node_id, inner, responsive, children):
    tag = semantic_tag(properties)
    id_value = _advanced_settings(properties).get("id")
    anchor = id_value if isinstance(id_value, str) and re.fullmatch(r"[^\s]+", id_value) else ""
    text = flat.get("text")
    text = text if isinstance(text, str) else ""
    if has_active_markup(text):
        text = escape(text)

    if local in CONTAINERS:
        if local == "ContainerLink":
            markup = "".join(_static_html(child) for child in children) or text
            return UniversalElement(node_id, "widget", "html",
                                    {"html": _anchor(markup, *link_details(flat))}, is_inner=inner)
        if tag in HTML_CONTAINERS:
            markup = "".join(_static_html(child) for child in children)
            return UniversalElement(node_id, "widget", "html", {"html": f"<{tag}>{markup}</{tag}>"},
                                    is_inner=inner)
        settings = {"_semantic_tag": tag} if tag in GROUP_TAGS else {}
        if anchor:
            settings["_element_id"] = anchor
        return UniversalElement(node_id, "container", settings=settings, elements=children,
                                is_inner=inner, responsive=responsive)

    if local in TEXT_TYPES:
        if local == "TextLink":
            widget, settings = "html", {"html": _anchor(text, *link_details(flat))}
        elif tag in HEADINGS:
            if re.search(r"<[a-zA-Z]", text):
                widget, settings = "html", {"html": f"<{tag}>{text}</{tag}>"}
            else:
                widget, settings = "heading", {"title": unescape(text), "header_size": tag}
                if anchor:
                    settings["_element_id"] = anchor
        elif tag in HTML_CONTAINERS or tag in {"span", "strong", "em", "pre"}:
            widget, settings = "html", {"html": f"<{tag}>{text}</{tag}>"}
        else:
            widget, settings = "text-editor", {"editor": text}
            if (tag == "p" or (not tag and local == "Paragraph")) and not _BLOCK_MARKUP.search(text):
                settings["_html_tag"] = "p"
    elif local == "Image":
        image = image_details(flat)
        if image["url"]:
            widget, settings = "image", {"image": image}
        else:
            widget, settings = "html", {"html": _marker(local, image["alt"])}
    elif local in CODE_TYPES:
        code = code_content(flat)
        markup = code if local == "HtmlCode" and not has_active_markup(code) else f"<pre>{escape(code)}</pre>"
        widget, settings = "html", {"html": markup}
    else:
        widget, settings = "html", {"html": _marker(local, unescape(text))}
    element = UniversalElement(node_id, "widget", widget, settings, is_inner=inner, responsive=responsive)
    if children:
        return UniversalElement(node_id, "container", elements=[element, *children],
                                is_inner=inner, responsive=responsive)
    return element
