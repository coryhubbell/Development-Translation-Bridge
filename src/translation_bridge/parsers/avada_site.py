"""Load Avada Builder page, layout, and library exports."""

from collections import Counter
from html import unescape
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from ..site_migration import ContentInventory, SiteExport, SitePage, slugify
from .avada import AvadaParser
from .avada_portable import (
    CARDS, CODE, IMAGES, INTEGRATION, REBUILD, SOCIAL, STATIC,
    code_text, element_link, image_details,
)
from .portable_markup import has_active_markup, omit_inline_styles, portable_url
from .shortcodes import parse_shortcodes
from .wordpress_export import ENCODED_CONTENT, attachment_urls, post_meta, read_wxr_channel


_BUILDER_TAG = re.compile(r"\[fusion_\w+\b")
_LIBRARY_TYPES = {
    "fusion_template": "template",
    "fusion_element": "element",
    "fusion_tb_section": "section",
    "fusion_form": "form",
    "fusion_off_canvas": "off-canvas",
}
_ELEMENT_REVIEW = {
    "fusion_images": "Rebuild the carousel or lightbox using the converted images",
    "fusion_accordion": "Review the accordion converted to expandable sections",
    "fusion_flip_boxes": "Review the static version of the flip cards",
    "fusion_counters_box": "Review the static counter values",
    "fusion_counters_circle": "Review the static counter values",
    "fusion_fontawesome": "Replace the Avada theme icon with a destination icon",
}


def _walk(nodes):
    for node in nodes:
        yield node
        yield from _walk(node["children"])


def _inspect(content, nodes, attachments):
    counts = ContentInventory(content).counts()
    rebuild = Counter()
    integrations = {match["name"] for match in INTEGRATION.finditer(content)}
    for node in _walk(nodes):
        tag, attrs, body = node["tag"], node["attrs"], node["content"]
        if tag in REBUILD or tag not in STATIC or tag in _ELEMENT_REVIEW:
            rebuild[tag] += 1
        if tag == "fusion_title" and (body or attrs.get("title")):
            counts["headings"] += 1
        if tag in CARDS:
            titles = ("title_front", "title_back") if tag == "fusion_flip_box" else ("title",)
            counts["headings"] += sum(bool(attrs.get(name)) for name in titles)
        if tag in {"fusion_title", "fusion_button"} | CARDS | IMAGES and element_link(attrs):
            counts["links"] += 1
        if tag in {"fusion_social_links", "fusion_sharing_box"}:
            counts["links"] += sum(bool(portable_url(unescape(value))) for key, value in attrs.items() if key in SOCIAL)
        if tag in IMAGES or tag in CARDS and attrs.get("image"):
            image = image_details(attrs, body if tag in IMAGES else "", attachments)
            if not image["url"]:
                rebuild["missing-image"] += 1
            elif tag in CARDS or not ContentInventory(body).images:
                counts["images"] += 1
        if tag in CODE:
            integrations.update(match["name"] for match in INTEGRATION.finditer(code_text(body)))
        if attrs.get("fusion_global"):
            rebuild["global-element"] += 1
        if attrs.get("hide_on_mobile") not in (None, "", "no", "small-visibility,medium-visibility,large-visibility"):
            rebuild["visibility"] += 1
        if attrs.get("conditional_render") or attrs.get("conditional_rendering"):
            rebuild["conditional-rendering"] += 1
        if body and tag not in CODE and has_active_markup(omit_inline_styles(body)):
            rebuild["active-markup"] += 1
    summary = [{
        "type": tag,
        "count": count,
        "reason": _ELEMENT_REVIEW.get(tag, "Review or rebuild this Avada feature on the destination"),
    } for tag, count in sorted(rebuild.items())]
    summary.extend({"type": name, "reason": "Reconnect the source plugin or layout"} for name in sorted(integrations))
    return counts, summary


def _page(content, member, source_id, title, route, *, url="", aliases=(), media=None, kind="content", placement=None):
    nodes = parse_shortcodes(content, ("fusion_",), preserve_markup=True)
    attachments = media or {}
    counts, rebuild = _inspect(content, nodes, attachments)
    if placement is not None:
        rebuild.append({"type": "layout-placement", "reason": "Assign the Avada layout on the destination"})
    return SitePage(
        id=source_id, title=title, kind=kind, route=route, member=member,
        document=AvadaParser(portable=True, attachments=attachments).parse_nodes(nodes),
        source_url=url, source_aliases=aliases, source_counts=counts, rebuild=rebuild, placement=placement,
    )


def _layout_kind(item, post_type):
    kind = _LIBRARY_TYPES.get(post_type, "content")
    if kind == "section":
        category = next(
            (term.get("nicename") or term.text for term in item.findall("category")
             if term.get("domain") == "fusion_tb_category"),
            "",
        )
        if category in {"header", "footer", "page_title_bar", "content"}:
            kind = category.replace("_", "-") if category != "content" else "content-layout"
    return kind


def _load_wxr(file, member):
    channel = read_wxr_channel(file, member)
    base = urlsplit(channel.findtext("{*}base_blog_url", ""))
    base_path = base.path.rstrip("/")
    items = channel.findall("item")
    media = attachment_urls(items)
    for index, item in enumerate(items, 1):
        post_type = item.findtext("{*}post_type", "")
        if post_type in {"attachment", "revision", "nav_menu_item"}:
            continue
        content = item.findtext(ENCODED_CONTENT, "")
        if not _BUILDER_TAG.search(content):
            content = post_meta(item).get("fusion_builder_content", "")
        if not _BUILDER_TAG.search(content):
            continue
        kind = _layout_kind(item, post_type)
        source_id = item.findtext("{*}post_id", "") or str(index)
        title = item.findtext("title", "") or f"Avada layout {source_id}"
        slug = slugify(item.findtext("{*}post_name", "") or title) or f"layout-{source_id}"
        url = item.findtext("link", "")
        permalink = urlsplit(url)
        aliases = ()
        placement = None
        if kind == "content":
            path = permalink.path
            is_plain = set(parse_qs(permalink.query)) & {"p", "page_id"}
            if not path or is_plain:
                route = f"/{slug}/"
            elif base_path and permalink.netloc == base.netloc and (
                    path.rstrip("/") == base_path or path.startswith(base_path + "/")):
                route = "/" if path.rstrip("/") == base_path else path[len(base_path):]
                aliases = (path,)
            else:
                route = path
        else:
            route = f"/templates/{kind}/{slug}/"
            placement = {"type": kind}
        yield _page(content, member, source_id, title, route, url=url, aliases=aliases,
                    media=media, kind=kind, placement=placement)


def load_avada_site(path: Path) -> SiteExport:
    """Accept WordPress WXR and Avada Builder shortcode files."""
    extensions = {".xml", ".txt", ".html"}
    root = path if path.is_dir() else path.parent
    files = sorted(f for f in root.rglob("*") if f.is_file() and f.suffix.lower() in extensions) if path.is_dir() else [path]
    pages = []
    for file in files:
        member = file.relative_to(root).as_posix()
        suffix = file.suffix.lower()
        if suffix == ".xml":
            pages.extend(_load_wxr(file, member))
        elif suffix in extensions:
            content = file.read_text(encoding="utf-8-sig")
            if not _BUILDER_TAG.search(content):
                if path.is_dir() and suffix == ".html":
                    continue
                raise ValueError(f"No Avada Builder shortcodes in {member}")
            route = "/" if member.lower() in {"index.html", "index.txt", "home.html", "home.txt"} else (
                f"/{Path(member).with_suffix('').as_posix()}/"
            )
            pages.append(_page(content, member, member, file.stem, route))
        else:
            raise ValueError("Avada expects a WordPress WXR export or saved Builder shortcodes")
    return SiteExport(
        "avada", "directory" if path.is_dir() else ("wordpress-wxr" if path.suffix.lower() == ".xml" else "shortcodes"),
        pages, issues=[{"type": "theme-styles", "reason": "Review Avada theme settings, inline styles, and breakpoints"}],
    )
