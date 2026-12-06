"""Render the portable subset of Breakdance page layouts."""

import json
import re

from .portable_markup import escape_fragment, portable_fragment, safe_url
from .universal import UniversalDocument, UniversalElement
from ..site_migration import ContentInventory, SitePage


META_KEY = "_breakdance_data"
IMAGE_TYPE = "EssentialElements\\Image"
_ELEMENT_PREFIX = "EssentialElements\\"
_MAX_NODES = 4_000
_MAX_DEPTH = 64
_BREAKPOINTS = {
    "breakpoint_base": None,
    "breakpoint_tablet_landscape": 1119,
    "breakpoint_tablet_portrait": 1023,
    "breakpoint_phone_landscape": 767,
    "breakpoint_phone_portrait": 479,
}
_LENGTH = re.compile(r"0|(?:[0-9]{1,4}(?:\.[0-9]{1,4})?|\.[0-9]{1,4})(?:px|em|rem|%)")
_SPACING_SIDES = ("top", "right", "bottom", "left")


def _object(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value if isinstance(value, str) else ""


def decode_layout(value):
    """Accept a saved tree, its post-meta wrapper, or a single exported element."""
    try:
        if isinstance(value, str):
            value = json.loads(value)
        if isinstance(value, dict) and META_KEY in value:
            value = value[META_KEY]
            if isinstance(value, str):
                value = json.loads(value)
        if isinstance(value, dict) and "tree_json_string" in value:
            value = json.loads(value["tree_json_string"])
    except (ValueError, TypeError, RecursionError) as error:
        raise ValueError("Invalid Breakdance layout JSON") from error
    document = _object(value)
    root = _object(document.get("root"))
    if _object(root.get("data")).get("type") == "root" and isinstance(root.get("children"), list):
        nodes = root["children"]
    elif isinstance(document.get("element"), dict):
        nodes = [document["element"]]
    else:
        raise ValueError("Expected a Breakdance layout tree or element export")
    validate_layout(nodes)
    return nodes


def validate_layout(nodes):
    if not nodes:
        raise ValueError("The Breakdance layout has no elements")
    if len(nodes) > _MAX_NODES:
        raise ValueError("Breakdance layout exceeds the element limit")
    pending = [(node, 1) for node in reversed(nodes)]
    count = 0
    while pending:
        node, depth = pending.pop()
        count += 1
        if depth > _MAX_DEPTH or count + len(pending) > _MAX_NODES:
            raise ValueError("Breakdance layout exceeds the element or nesting limit")
        data = _object(_object(node).get("data"))
        children = _object(node).get("children")
        if not _text(data.get("type")) or not isinstance(children, list):
            raise ValueError("Invalid Breakdance layout element")
        if count + len(pending) + len(children) > _MAX_NODES:
            raise ValueError("Breakdance layout exceeds the element limit")
        pending.extend((child, depth + 1) for child in reversed(children))


def _element_content(data):
    return _object(_object(_object(data.get("properties")).get("content")).get("content"))


def local_image_objects(nodes):
    """Yield the Media Library objects stored in known Image elements."""
    pending = list(reversed(nodes))
    while pending:
        node = pending.pop()
        data = node["data"]
        if data["type"] == IMAGE_TYPE:
            image = _object(_element_content(data).get("image"))
            if image and image.get("type") != "external_image":
                yield image
        pending.extend(reversed(node["children"]))


def source_attachment_id(image):
    identifier = image.get("id")
    if type(identifier) not in {int, str}:
        return ""
    value = str(identifier)
    return value if re.fullmatch(r"[1-9][0-9]{0,18}", value) else ""


def _issue(kind, description, **details):
    return {"type": kind, **details, "reason": description}


def globals_issue():
    return _issue("breakdance-settings",
                  "Review site-wide styles, classes, templates, and dynamic data separately. "
                  "Any responsive spacing in this preview uses Breakdance's default breakpoint widths.")


def layout_issue(has_content):
    reason = ("Review the Breakdance layout alongside the existing WordPress content."
              if has_content else "Breakdance metadata could not produce a page preview. "
              "Open the original layout in Breakdance or supply rendered HTML.")
    return _issue("breakdance-layout", reason)


def _image_markup(content, attachments, findings):
    image = _object(content.get("image"))
    attachment = attachments.get(source_attachment_id(image), {}) if image.get("type") != "external_image" else {}
    sizes = _object(image.get("sizes"))
    name = _text(content.get("size")) or "full"
    selected = _object(sizes.get(name)) or _object(sizes.get("full"))
    src = safe_url(selected.get("url"), image=True) or safe_url(image.get("url"), image=True)
    if (not src or name == "full") and attachment:
        src = safe_url(attachment.get("url"), image=True) or src
    if not src:
        findings.add("unresolved image")
        return "<p>Review Breakdance image.</p>"
    alt_setting = _object(content.get("alt"))
    alt = image.get("alt", attachment.get("alt", ""))
    if alt_setting.get("alt") == "disable":
        alt = ""
    elif alt_setting.get("alt") == "custom":
        alt = alt_setting.get("custom_alt")
    dimensions = "".join(
        f' {key}="{value}"' for key in ("width", "height")
        if type(value := selected.get(key)) is int and 0 < value <= 100_000
    )
    markup = f'<img src="{escape_fragment(src)}" alt="{escape_fragment(_text(alt))}"{dimensions}>'
    caption = _object(content.get("caption"))
    if text := _text(image.get("caption") if caption.get("from_library") else caption.get("caption")):
        markup += f"<figcaption>{portable_fragment(text, findings)}</figcaption>"
    link = _object(content.get("link"))
    if link.get("link_type") == "url" and (url := safe_url(link.get("url"))):
        markup = f'<a href="{escape_fragment(url)}">{markup}</a>'
    elif link.get("link_type"):
        findings.add("image link or lightbox")
    return f"<figure>{markup}</figure>"


def _spacing(kind, design, rules, selector, findings):
    if kind == "Section":
        padding = _object(design.get("spacing")).get("padding")
        supported = {"spacing"}
        if set(_object(design.get("spacing"))) - {"padding"}:
            findings.add("other spacing settings")
    elif kind == "Div":
        container = _object(design.get("container"))
        padding = _object(container.get("padding")).get("padding")
        supported = {"container"}
        if set(container) - {"padding"} or set(_object(container.get("padding"))) - {"padding"}:
            findings.add("other container styles")
    else:
        padding, supported = None, set()
    if any(value for key, value in design.items() if key not in supported):
        findings.add("other design settings")
    if not padding:
        return
    if not isinstance(padding, dict) or set(padding) - _BREAKPOINTS.keys():
        findings.add("custom breakpoints or padding")
    for breakpoint, sides in _object(padding).items():
        if breakpoint not in _BREAKPOINTS:
            continue
        if not isinstance(sides, dict) or set(sides) - set(_SPACING_SIDES):
            findings.add("unsupported padding")
        declarations = []
        for side in _SPACING_SIDES:
            length = _text(_object(_object(sides).get(side)).get("style"))
            if _LENGTH.fullmatch(length):
                declarations.append(f"padding-{side}:{length};")
            elif _object(sides).get(side):
                findings.add("unsupported padding")
        if declarations:
            rules[breakpoint].append(f"{selector}{{{''.join(declarations)}}}")


def render_layout(nodes, attachments):
    rules = {breakpoint: [] for breakpoint in _BREAKPOINTS}
    rebuild = []
    count = 0

    def render(node):
        nonlocal count
        count += 1
        number = count
        data = node["data"]
        element = data["type"]
        kind = element.removeprefix(_ELEMENT_PREFIX) if element.startswith(_ELEMENT_PREFIX) else ""
        properties = _object(data.get("properties"))
        content = _element_content(data)
        tag, markup, findings = "", "", set()
        if kind in {"Section", "Div"}:
            tag = "section" if kind == "Section" else "div"
        elif kind == "Heading":
            tag = _text(content.get("tags")) or "h2"
            if tag not in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                tag = "h2"
                findings.add("custom heading tag")
            markup = portable_fragment(_text(content.get("text")), findings)
        elif kind in {"RichText", "Text"}:
            markup = portable_fragment(_text(content.get("text")), findings)
            if kind == "Text" and not markup.startswith(("<p>", "<p ")):
                tag = "p"
        elif kind == "Image":
            markup = _image_markup(content, attachments, findings)
        else:
            rebuild.append(_issue("breakdance-element", "Rebuild this Breakdance element and its dependencies.",
                                  node=number, element=element))
            markup = f"<p>Review Breakdance element: {escape_fragment(element)}.</p>"
        scoped = f"devtb-breakdance-node-{number}"
        _spacing(kind, _object(properties.get("design")), rules, f".devtb-breakdance .{scoped}", findings)
        if any(value for key, value in properties.items() if key not in {"content", "design", "meta"}):
            findings.add("advanced settings or dynamic data")
        if any(value for key, value in _object(properties.get("content")).items() if key != "content"):
            findings.add("additional content settings")
        if findings:
            rebuild.append(_issue("breakdance-element-settings", "Review settings omitted from the static preview.",
                                  node=number, items=sorted(findings)))
        children = "".join(render(child) for child in node["children"])
        if tag in {"section", "div"}:
            return f'<{tag} class="{scoped}">{children}</{tag}>' if children else ""
        # Unexpected children remain visible without nesting them in a heading or paragraph.
        return (f"<{tag}>{markup}</{tag}>" if tag and markup.strip() else markup.strip()) + children

    markup = "".join(render(node) for node in nodes)
    if not markup.strip():
        raise ValueError("The Breakdance layout rendered no visible elements")
    css = [".devtb-breakdance img{max-width:100%;height:auto;}", *rules["breakpoint_base"]]
    queries = []
    for breakpoint, width in _BREAKPOINTS.items():
        if width is not None and rules[breakpoint]:
            query = f"(max-width: {width}px)"
            queries.append(query)
            css.append(f"@media {query}{{{''.join(rules[breakpoint])}}}")
    return f'<div class="devtb-breakdance">{markup}</div>', "\n".join(css), queries, rebuild


def make_page(nodes, attachments, source_id, title, member, route, *, kind="page", url=""):
    markup, stylesheet, queries, rebuild = render_layout(nodes, attachments)
    return SitePage(source_id, title, kind, member, route,
                    UniversalDocument(elements=[UniversalElement("", "widget", "html", {"html": markup})]),
                    source_url=url, source_counts=ContentInventory(markup).counts(), rebuild=rebuild,
                    stylesheet=stylesheet, media_queries=queries)
