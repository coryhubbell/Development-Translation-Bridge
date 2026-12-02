"""Static equivalents for Avada layouts and their Builder elements."""

from base64 import b64decode
from binascii import Error
from html import escape, unescape
from html.parser import HTMLParser
import re

from .portable_markup import has_active_markup, omit_inline_styles, portable_url
from .universal import UniversalElement


LAYOUTS = {
    "fusion_builder_container": "section",
    "fusion_builder_row": "container",
    "fusion_builder_row_inner": "container",
    "fusion_builder_column": "column",
    "fusion_builder_column_inner": "column",
    "fusion_nested_columns": "container",
}
GROUPS = {
    "fusion_accordion", "fusion_content_boxes", "fusion_counters_box", "fusion_counters_circle",
    "fusion_flip_boxes", "fusion_images", "fusion_testimonials",
}
CARDS = {"fusion_content_box", "fusion_flip_box"}
IMAGES = {"fusion_image", "fusion_imageframe"}
CODE = {"fusion_code", "fusion_code_block"}
STATS = {"fusion_counter_box", "fusion_counter_circle", "fusion_progress", "fusion_progressbar"}
REBUILD = {
    "fusion_accordion", "fusion_flip_boxes", "fusion_images", "fusion_testimonials",
    "fusion_counters_box", "fusion_counters_circle", "fusion_social_links", "fusion_sharing_box",
} | CODE
STATIC = set(LAYOUTS) | GROUPS | CARDS | IMAGES | CODE | STATS | {
    "__markup__", "fusion_text", "fusion_title", "fusion_button", "fusion_toggle",
    "fusion_checklist", "fusion_li_item", "fusion_separator", "fusion_section_separator",
    "fusion_fontawesome", "fusion_social_links", "fusion_sharing_box", "fusion_testimonial",
}
SOCIAL = {
    "facebook", "twitter", "x", "instagram", "linkedin", "youtube", "vimeo",
    "pinterest", "email", "rss", "tiktok", "github", "soundcloud", "discord",
}
INTEGRATION = re.compile(r"\[/?(?P<name>contact-form-7|rev_slider|layerslider|fusion_form|fusion_tb_section)\b[^\]]*\]", re.I)
_COLUMN_FRACTION = re.compile(r"([1-9]\d{0,2})[_/]([1-9]\d{0,2})")
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_GROUP_TAGS = {"section", "article", "main", "aside", "header", "footer", "nav", "div"}


class _FirstImage(HTMLParser):
    def __init__(self, content):
        super().__init__()
        self.attrs = {}
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        if tag == "img" and not self.attrs:
            self.attrs = dict(attrs)


def element_link(attrs):
    return portable_url(unescape(attrs.get("link") or attrs.get("url") or attrs.get("title_link", "")))


def image_details(attrs, content, attachments):
    embedded = _FirstImage(content).attrs if "<" in content else {}
    source = unescape(attrs.get("src") or attrs.get("image") or embedded.get("src") or "")
    media_id = attrs.get("image_id") or attrs.get("attachment_id") or source
    attachment = attachments.get(media_id, {})
    if not source or source.isdigit():
        if source.isdigit() or "<" in content:
            source = attachment.get("url", "")
        else:
            candidate = content.strip()
            source = candidate if candidate.startswith(("https://", "http://", "/")) else attachment.get("url", "")
    alt = attrs.get("alt") or attrs.get("image_alt") or embedded.get("alt") or attachment.get("alt", "")
    return {"url": portable_url(source), "alt": unescape(alt)}


def code_text(content):
    try:
        return b64decode("".join(content.split()), validate=True).decode("utf-8")
    except (Error, ValueError):
        return content


def _literal_source(text):
    escaped = escape(text).replace("[", "&#91;").replace("]", "&#93;")
    return f"<pre>{escaped}</pre>"


def rich_markup(text):
    markup = omit_inline_styles(INTEGRATION.sub("", text))
    return _literal_source(text) if has_active_markup(markup) else markup


def _text(value):
    if not value:
        return None
    return UniversalElement("", "widget", "text-editor", {"editor": rich_markup(value)})


def _html(markup):
    return UniversalElement("", "widget", "html", {"html": markup})


def _link(label, href, target=""):
    if not href:
        return label
    flags = ' target="_blank" rel="noopener"' if target == "_blank" else ""
    return f'<a href="{escape(href)}"{flags}>{label}</a>'


def _heading(value, tag="h2", href="", target="", anchor=""):
    markup = rich_markup(value)
    if "<" in markup or href:
        id_attr = f' id="{escape(anchor)}"' if anchor else ""
        return _html(f"<{tag}{id_attr}>{_link(markup, href, target)}</{tag}>")
    settings = {"title": unescape(markup), "header_size": tag}
    if anchor:
        settings["_element_id"] = anchor
    return UniversalElement("", "widget", "heading", settings)


def _image(image, href="", target="", caption=""):
    if not image["url"]:
        return _placeholder("fusion_image", "Image source unavailable")
    if not href and not caption:
        return UniversalElement("", "widget", "image", {"image": image})
    markup = f'<img src="{escape(image["url"])}" alt="{escape(image["alt"])}" class="img-fluid">'
    markup = _link(markup, href, target)
    if caption:
        markup = f"<figure>{markup}<figcaption>{rich_markup(caption)}</figcaption></figure>"
    return _html(markup)


def _placeholder(tag, text=""):
    return _html(f'<div class="devtb-unconverted" data-devtb-source="avada:{escape(tag)}">{rich_markup(text)}</div>')


def _group(children, kind="container", settings=None, inner=True):
    return UniversalElement("", kind, settings=settings or {}, elements=[child for child in children if child], is_inner=inner)


def _layout(tag, attrs, children, is_inner):
    settings = {}
    anchor = attrs.get("id", "")
    if anchor and not any(ch.isspace() for ch in anchor):
        settings["_element_id"] = anchor
    semantic = attrs.get("html_tag", "")
    if semantic in _GROUP_TAGS:
        settings["_semantic_tag"] = semantic
    if tag in {"fusion_builder_column", "fusion_builder_column_inner"}:
        fraction = _COLUMN_FRACTION.fullmatch(attrs.get("type", ""))
        if fraction and int(fraction[1]) <= int(fraction[2]):
            settings["_column_size"] = 100 * int(fraction[1]) / int(fraction[2])
        else:
            width = attrs.get("width", "")
            if re.fullmatch(r"\d{1,3}(?:\.\d+)?%", width) and 0 < float(width[:-1]) <= 100:
                settings["_column_size"] = float(width[:-1])
    if children and all(item.el_type == "column" for item in children if item):
        if settings.get("_element_id") or settings.get("_semantic_tag"):
            children = [_group(children, settings={"_layout_grid": True})]
        else:
            settings["_layout_grid"] = True
    return _group(children, LAYOUTS[tag], settings, is_inner)


def _card(tag, attrs, content, attachments, children):
    labels = ("title_front", "title_back") if tag == "fusion_flip_box" else ("title",)
    headings = [_heading(attrs[label], "h3") for label in labels if attrs.get(label)]
    body = [_text(attrs.get("text_front")), _text(content)]
    if attrs.get("image"):
        body.insert(0, _image(image_details(attrs, "", attachments)))
    if href := element_link(attrs):
        label = attrs.get("linktext") or attrs.get("link_text") or attrs.get("title") or "Read more"
        body.append(_html(_link(escape(unescape(label)), href, attrs.get("link_target", ""))))
    return _group([*headings, *body, *children])


def parse_portable_node(node, is_inner, attachments):
    tag, attrs, content = node["tag"], node["attrs"], node["content"]
    href = element_link(attrs)
    if tag == "fusion_checklist":
        items = "".join(
            f"<li>{rich_markup(item['content'])}</li>"
            for item in node["children"] if item["tag"] == "fusion_li_item"
        )
        return _html(f"<ul>{items}</ul>") if items else _text(content)

    children = [
        child for item in node["children"]
        if (child := parse_portable_node(item, True, attachments)) is not None
    ]
    if tag in LAYOUTS:
        return _layout(tag, attrs, [_text(content), *children] if content else children, is_inner)
    if tag in GROUPS:
        return _group([_text(content), *children], inner=is_inner)
    if tag in CARDS:
        return _card(tag, attrs, content, attachments, children)
    if tag in IMAGES:
        caption = attrs.get("caption") or attrs.get("caption_title", "")
        return _image(image_details(attrs, content, attachments), href, attrs.get("linktarget", ""), caption)
    if tag in {"__markup__", "fusion_text", "fusion_li_item"}:
        values = [_text(content), *children]
        return _group(values, inner=is_inner) if children else values[0]
    if tag == "fusion_title":
        size = attrs.get("size", "2").removeprefix("h")
        level = f"h{size}"
        return _heading(content or attrs.get("title", ""), level if level in _HEADINGS else "h2",
                        href, attrs.get("link_target", ""), attrs.get("id", ""))
    if tag == "fusion_button":
        label = unescape(re.sub(r"<[^>]+>", "", content)).strip() or unescape(attrs.get("title", ""))
        if not href:
            return _text(label)
        link = {"url": href, "is_external": attrs.get("target") == "_blank"}
        return UniversalElement("", "widget", "button", {
            "text": label, "link": link, "background_color": "#0d6efd", "button_text_color": "#ffffff",
        })
    if tag == "fusion_toggle":
        title = escape(unescape(attrs.get("title", "")))
        details = _html(f"<details><summary>{title}</summary><div>{rich_markup(content)}</div></details>")
        return _group([details, *children]) if children else details
    if tag in {"fusion_separator", "fusion_section_separator"}:
        return UniversalElement("", "widget", "divider")
    if tag in CODE:
        return _html(_literal_source(code_text(content)))
    if tag in STATS:
        value = attrs.get("value") or attrs.get("percentage") or ""
        unit = attrs.get("unit", "")
        return _group([_text(" ".join(part for part in (content, escape(value + unit)) if part)), *children])
    if tag == "fusion_testimonial":
        return _text(" ".join(value for value in (content, escape(attrs.get("name", "")),
                                                 escape(attrs.get("company", ""))) if value))
    if tag in {"fusion_social_links", "fusion_sharing_box"}:
        links = [f"<li>{_link(name.title(), portable_url(unescape(value)))}</li>"
                 for name, value in attrs.items() if name in SOCIAL and portable_url(unescape(value))]
        return _html(f'<ul>{"".join(links)}</ul>') if links else _placeholder(tag)
    if tag == "fusion_fontawesome":
        return _placeholder(tag)
    marker = _placeholder(tag, content or attrs.get("title", ""))
    return _group([marker, *children], inner=is_inner) if children else marker
