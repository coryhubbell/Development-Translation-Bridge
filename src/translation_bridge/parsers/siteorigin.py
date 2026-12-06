"""Render portable SiteOrigin widgets and layout data without the WordPress runtime."""

from html import escape
import re
from urllib.parse import urlsplit

from .htmlbase import _TreeBuilder
from .php_serialized import read_php_data
from .portable_markup import portable_url
from .universal import UniversalDocument, UniversalElement
from ..site_migration import ContentInventory, SitePage


DEFAULT_MOBILE_WIDTH = 780
_SAFE_TAGS = set("""
    a abbr b blockquote br caption cite code dd del details div dl dt em figcaption figure
    h1 h2 h3 h4 h5 h6 hr i img li mark ol p pre s small span strong sub summary sup table
    tbody td th thead tfoot tr u ul
""".split())
_OMIT = {"script", "style", "iframe", "object", "embed", "svg", "math", "template",
         "form", "input", "button", "select", "textarea", "link", "meta", "head"}
_VOID = {"br", "hr", "img"}
_WIDGET_CONTENT = {"WP_Widget_Custom_HTML": "content", "WP_Widget_Text": "text",
                   "SiteOrigin_Widget_Editor_Widget": "text"}
_TOKEN = re.compile(r"[a-zA-Z_][a-zA-Z0-9_-]*")
_LENGTH = re.compile(r"0|(?:[0-9]{1,4}(?:\.[0-9]{1,4})?|\.[0-9]{1,4})(?:px|em|rem|%)", re.I)
_SHORTCODE = re.compile(r"\[/?[a-zA-Z][\w-]*(?:\s|\]|/)")


def _object(value):
    return value if isinstance(value, dict) else {}


def _string(value):
    return value if isinstance(value, str) else ""


def _fragment(value):
    # Square brackets must survive as text when imported into WordPress.
    return escape(value, quote=True).replace("[", "&#91;").replace("]", "&#93;")


def _url(value, *, image=False):
    value = _string(value).strip()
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
        if not fields or len(fields) > 2 or not _url(fields[0], image=True):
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
            if safe := _url(value, image=tag == "img"):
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
    content = "".join(_fragment(part) if isinstance(part, str) else _render_node(part, findings, depth + 1)
                      for part in node.parts)
    if tag not in _SAFE_TAGS:
        if tag != "__root__":
            findings.add(f"unsupported HTML tag {tag}")
        return content
    if tag == "img" and not any(name == "src" for name, _ in attributes):
        return ""
    if tag == "img" and not any(name == "alt" for name, _ in attributes):
        attributes.append(("alt", ""))
    attrs = "".join(f' {name}="{_fragment(value)}"' for name, value in attributes)
    return f"<{tag}{attrs}>" if tag in _VOID else f"<{tag}{attrs}>{content}</{tag}>"


def _widget_markup(widget, attachments, findings):
    info = _object(widget.get("panels_info"))
    kind = _string(info.get("class"))
    title = _string(widget.get("title"))
    if kind in _WIDGET_CONTENT:
        source = _string(widget.get(_WIDGET_CONTENT[kind]))
        if _SHORTCODE.search(source):
            findings.add("shortcodes")
        parser = _TreeBuilder()
        parser.feed(source)
        parser.close()
        body = _render_node(parser.root, findings)
    elif kind == "WP_Widget_Media_Image":
        attachment = attachments.get(str(widget.get("attachment_id")), {})
        src = _url(attachment.get("url") or widget.get("url"), image=True)
        alt = _string(widget.get("alt")) if "alt" in widget else attachment.get("alt", "")
        if src:
            body = f'<img src="{_fragment(src)}" alt="{_fragment(alt)}">'
        else:
            findings.add("unresolved WordPress attachment")
            body = ""
    else:
        return None
    return (f"<h3>{_fragment(title)}</h3>" if title else "") + body


def _padding(style, key, rebuild, row):
    value = style.get(key)
    if not value:
        return ""
    if isinstance(value, str) and (values := value.split()) and len(values) <= 4 and all(_LENGTH.fullmatch(v) for v in values):
        return "padding:" + " ".join(values) + ";"
    rebuild.append({"type": "siteorigin-style", "row": row, "property": key,
                    "reason": "Review a row spacing value that needs manual setup."})
    return ""


def _column_widths(cells):
    weights = [cell.get("weight") for cell in cells]
    if not all(type(weight) in {int, float} and 0 < weight <= 1 for weight in weights):
        weights = [1] * len(cells)
    total = sum(weights)
    return " ".join(f"minmax(0,{weight / total * 100:.6g}%)" for weight in weights)


def decode_wxr_layout(value):
    return read_php_data(value.encode("utf-8"))


def is_widget_mirror(markup):
    """Recognize a complete classic editor mirror before replacing post content."""
    if "[siteorigin_widget " not in markup or "<!-- wp:" in markup:
        return False
    tree = _TreeBuilder()
    tree.feed(markup)
    tree.close()
    parts = [part for part in tree.root.parts if not isinstance(part, str) or part.strip()]
    if not parts or isinstance(parts[0], str):
        return False
    layout, *extra = parts
    if layout.tag != "div" or "panel-layout" not in (layout.attrs.get("class") or "").split():
        return False
    return not extra or (
        len(extra) == 1 and not isinstance(extra[0], str) and extra[0].tag == "style"
        and "data-panels-style-for-post" in extra[0].attrs
    )


def render_layout(layout, attachments, mobile_width=DEFAULT_MOBILE_WIDTH):
    layout = _object(layout)
    widgets, rows, cells = (layout.get(key) for key in ("widgets", "grids", "grid_cells"))
    if not all(isinstance(part, list) and len(part) <= 4_000 and all(isinstance(item, dict) for item in part)
               for part in (widgets, rows, cells)) or not rows or not cells:
        raise ValueError("Expected a SiteOrigin layout with widgets, grids and grid_cells")
    row_cells = [[] for _ in rows]
    for cell in cells:
        grid = cell.get("grid")
        if type(grid) is not int or not 0 <= grid < len(rows):
            raise ValueError("SiteOrigin column references an unknown row")
        row_cells[grid].append(cell)
    slots = [[[] for _ in group] for group in row_cells]
    rebuild = []
    for number, widget in enumerate(widgets, 1):
        info = _object(widget.get("panels_info"))
        grid, cell = info.get("grid"), info.get("cell")
        if (type(grid) is not int or type(cell) is not int or not 0 <= grid < len(slots)
                or not 0 <= cell < len(slots[grid])):
            raise ValueError("SiteOrigin widget references an unknown column")
        findings = set()
        markup = _widget_markup(widget, attachments, findings)
        kind = _string(info.get("class")) or "unknown"
        if markup is None:
            rebuild.append({"type": "siteorigin-widget", "widget": number, "class": kind,
                            "reason": "Rebuild this widget and reconnect any WordPress dependencies."})
            markup = f"<p>Review SiteOrigin widget: {_fragment(kind)}.</p>"
        if findings:
            rebuild.append({"type": "siteorigin-widget-markup", "widget": number, "items": sorted(findings),
                            "reason": "Review widget markup and dependencies that need manual setup."})
        if _object(info.get("style")):
            rebuild.append({"type": "siteorigin-style", "widget": number,
                            "reason": "Review widget styles from the source layout."})
        slots[grid][cell].append(markup)

    content = []
    rules = [".devtb-siteorigin img{max-width:100%;height:auto;}"]
    mobile_rules = []
    for index, (row, columns, group) in enumerate(zip(rows, slots, row_cells), 1):
        if not columns or type(row.get("cells")) is not int or row["cells"] != len(columns):
            raise ValueError("SiteOrigin row column count disagrees with grid_cells")
        style = _object(row.get("style"))
        scoped = f"devtb-siteorigin-row-{index}"
        classes = " ".join(token for token in _string(style.get("class")).split() if _TOKEN.fullmatch(token))
        identifier = _string(style.get("id"))
        identifier = f' id="{identifier}"' if _TOKEN.fullmatch(identifier) else ""
        selector = f".devtb-siteorigin .{scoped}"
        rules.append(f"{selector}{{display:grid;grid-template-columns:{_column_widths(group)};"
                     f"{_padding(style, 'padding', rebuild, index)}}}")
        mobile = _padding(style, "mobile_padding", rebuild, index)
        if style.get("collapse_behaviour") != "no_collapse" and len(columns) > 1:
            mobile += "grid-template-columns:minmax(0,1fr);"
            if style.get("collapse_order") == "right-top":
                for column in range(1, len(columns) + 1):
                    mobile_rules.append(f"{selector}>.devtb-siteorigin-column:nth-child({column}){{order:{-column};}}")
        if mobile:
            mobile_rules.append(f"{selector}{{{mobile}}}")
        supported = {"class", "id", "padding", "mobile_padding", "collapse_behaviour", "collapse_order"}
        unsupported = sorted(key for key, value in style.items() if key not in supported and value)
        if unsupported or any(_object(cell.get("style")) for cell in group):
            rebuild.append({"type": "siteorigin-style", "row": index, "properties": unsupported,
                            "reason": "Review tablet settings, row styles or column styles from the source."})
        cells_markup = "".join(f'<div class="devtb-siteorigin-column">{"".join(column)}</div>' for column in columns)
        classes = f"{scoped} {classes}".strip()
        content.append(f'<div class="{classes}"{identifier}>{cells_markup}</div>')
    queries = [f"(max-width: {mobile_width}px)"] if mobile_rules else []
    if mobile_rules:
        rules.append(f"@media {queries[0]}{{{''.join(mobile_rules)}}}")
    return f'<div class="devtb-siteorigin">{"".join(content)}</div>', "\n".join(rules), queries, rebuild


def make_page(layout, attachments, source_id, title, member, route, *,
              kind="page", url="", mobile_width=DEFAULT_MOBILE_WIDTH):
    markup, stylesheet, queries, rebuild = render_layout(layout, attachments, mobile_width)
    return SitePage(source_id, title, kind, member, route,
                    UniversalDocument(elements=[UniversalElement("", "widget", "html", {"html": markup})]),
                    source_url=url, source_counts=ContentInventory(markup).counts(), rebuild=rebuild,
                    stylesheet=stylesheet, media_queries=queries)


def breakpoint_issue(mobile_width, *, supplied=False):
    reason = ("Applied the supplied mobile width. Review tablet settings and global layout styles."
              if supplied else "The export omits site-wide breakpoints. Confirm the default mobile width and review tablet and global layout styles.")
    return {"type": "siteorigin-breakpoints", "mobile_width": mobile_width, "reason": reason}
