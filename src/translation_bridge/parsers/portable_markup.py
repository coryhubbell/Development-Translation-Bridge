"""Checks for carrying static builder markup and URLs into generated documents."""

from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from .htmlbase import _TreeBuilder


def portable_url(value):
    value = value.strip() if isinstance(value, str) else ""
    try:
        scheme = urlsplit(value).scheme
    except ValueError:
        return ""
    if scheme not in {"", "https", "http", "mailto", "tel"}:
        return ""
    return value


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
            if name in {"href", "src", "poster", "background"} and value and not portable_url(value):
                self.active = True
            if name == "style" and value and re.search(r"[\x5c@()]|\bexpression\b", value, re.I):
                self.active = True


def has_active_markup(markup: str) -> bool:
    return _MarkupCheck(markup).active


class _WithoutStyles(HTMLParser):
    """Keep rich text structure and attributes while removing inline presentation."""

    def __init__(self, markup):
        super().__init__(convert_charrefs=False)
        self.pieces = []
        self.feed(markup)
        self.close()

    def _tag(self, tag, attrs, end):
        attrs = "".join(
            f' {name}="{escape(value, quote=True)}"' if value is not None else f" {name}"
            for name, value in attrs if name != "style"
        )
        self.pieces.append(f"<{tag}{attrs}{end}>")

    def handle_starttag(self, tag, attrs):
        self._tag(tag, attrs, "")

    def handle_startendtag(self, tag, attrs):
        self._tag(tag, attrs, "/")

    def handle_endtag(self, tag):
        self.pieces.append(f"</{tag}>")

    def handle_data(self, data):
        self.pieces.append(data)

    def handle_entityref(self, name):
        self.pieces.append(f"&{name};")

    def handle_charref(self, name):
        self.pieces.append(f"&#{name};")


def omit_inline_styles(markup: str) -> str:
    return "".join(_WithoutStyles(markup).pieces)


_SAFE_TAGS = set("""
    a abbr b blockquote br caption cite code dd del details div dl dt em figcaption figure
    h1 h2 h3 h4 h5 h6 hr i img li mark ol p pre s small span strong sub summary sup table
    tbody td th thead tfoot tr u ul
""".split())
_OMIT = {"script", "style", "iframe", "object", "embed", "svg", "math", "template",
         "form", "input", "button", "select", "textarea", "link", "meta", "head"}
_VOID = {"br", "hr", "img"}
_SHORTCODE = re.compile(r"\[/?[a-zA-Z][\w-]*(?:\s|\]|/)")


def escape_fragment(value):
    # Square brackets must survive as text when imported into WordPress.
    return escape(value, quote=True).replace("[", "&#91;").replace("]", "&#93;")


def safe_url(value, *, image=False):
    value = value.strip() if isinstance(value, str) else ""
    if not value or any(char.isspace() or ord(char) < 32 or char == "\\" for char in value):
        return ""
    safe = portable_url(value)
    if safe and image and urlsplit(safe).scheme not in {"", "http", "https"}:
        return ""
    return safe


def _image_srcset(value):
    sources = []
    for item in value.split(","):
        fields = item.split()
        if not fields or len(fields) > 2 or not safe_url(fields[0], image=True):
            return ""
        if len(fields) == 2 and not re.fullmatch(r"(?:[1-9]\d*w|\d+(?:\.\d+)?x)", fields[1]):
            return ""
        sources.append(" ".join(fields))
    return ", ".join(sources)


def _render_node(node, findings, depth=0):
    tag = node.tag
    if depth > 64 or tag in _OMIT:
        findings.add("active or deeply nested HTML")
        return ""
    attributes = []
    for name, value in node.attrs.items():
        if value is None:
            continue
        if name in {"id", "class", "title", "lang", "dir"}:
            attributes.append((name, value))
        elif (tag == "a" and name == "href") or (tag == "img" and name == "src"):
            if safe := safe_url(value, image=tag == "img"):
                attributes.append((name, safe))
            else:
                findings.add("unsafe URL")
        elif tag == "img" and name in {"alt", "width", "height", "sizes"}:
            attributes.append((name, value))
        elif tag == "img" and name == "srcset":
            if sources := _image_srcset(value):
                attributes.append((name, sources))
            else:
                findings.add("unsupported responsive image sources")
        elif (tag in {"td", "th"} and name in {"colspan", "rowspan", "scope"}) or (tag == "ol" and name == "start"):
            attributes.append((name, value))
        elif name == "style" or name.startswith("on") or name in {"srcdoc", "ping"}:
            findings.add("inline style or runtime attributes")
    content = "".join(escape_fragment(part) if isinstance(part, str) else _render_node(part, findings, depth + 1)
                      for part in node.parts)
    if tag not in _SAFE_TAGS:
        if tag != "__root__":
            findings.add(f"unsupported HTML tag {tag}")
        return content
    if tag == "img" and not any(name == "src" for name, _ in attributes):
        return ""
    if tag == "img" and not any(name == "alt" for name, _ in attributes):
        attributes.append(("alt", ""))
    attrs = "".join(f' {name}="{escape_fragment(value)}"' for name, value in attributes)
    return f"<{tag}{attrs}>" if tag in _VOID else f"<{tag}{attrs}>{content}</{tag}>"


def portable_fragment(markup, findings):
    if _SHORTCODE.search(markup):
        findings.add("shortcodes")
    parser = _TreeBuilder()
    parser.feed(markup)
    parser.close()
    return _render_node(parser.root, findings)
