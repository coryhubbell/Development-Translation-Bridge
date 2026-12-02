"""Checks for carrying static builder markup and URLs into generated documents."""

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
