"""Checks for carrying static builder markup and URLs into generated documents."""

from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit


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
