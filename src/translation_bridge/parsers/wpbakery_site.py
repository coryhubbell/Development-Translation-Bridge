"""Read WPBakery page exports and their generated responsive styles."""

from hashlib import sha256
from html import unescape
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from ..site_migration import ContentInventory, SiteExport, SitePage, slugify
from .shortcodes import parse_shortcodes
from .wpbakery import THEME_SHORTCODE, WPBakeryParser, _vc_link, design_classes
from .wpbakery_styles import portable_styles


_ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"
_POST_CSS = ("_wpb_shortcodes_custom_css", "_wpb_post_custom_css")
_TAGS_TO_REBUILD = {"vc_raw_js", "vc_raw_html", "vc_basic_grid", "vc_masonry_grid", "vc_posts_slider"}


def _children(node, name):
    return node.findall(f"{{*}}{name}")


def _meta(node) -> dict:
    return {
        meta.findtext("{*}meta_key", ""): meta.findtext("{*}meta_value", "")
        for meta in _children(node, "postmeta")
    }


def _flatten(nodes: list):
    for node in nodes:
        yield node
        yield from _flatten(node["children"])


def _page(member, title, route, content, css=(), source_url="", media=None, source_id="") -> SitePage:
    parsed = parse_shortcodes(content, ("vc_",))
    nodes = list(_flatten(parsed))
    scope = sha256(f"{source_url or member}:{route}".encode()).hexdigest()[:12]
    aliases = sorted({name for node in nodes for name in design_classes(node["attrs"])})
    hooks = {alias: f"devtb-wpb-{scope}-{index}" for index, alias in enumerate(aliases, 1)}
    inline = (unescape(node["attrs"].get("css", "")) for node in nodes)
    stylesheet, media_queries, skipped = portable_styles(
        "\n".join(dict.fromkeys([*inline, *css])), hooks
    )
    # Avoid markup wrappers for classes whose rules could not be migrated.
    emitted = set(re.findall(r"\.(devtb-wpb-[a-z0-9-]+)", stylesheet))
    hooks = {key: value for key, value in hooks.items() if value in emitted}
    counts = ContentInventory(content).counts()
    rebuild = [
        {"type": name, "reason": "Reconnect the source theme or plugin shortcode"}
        for name in sorted(set(THEME_SHORTCODE.findall(content)))
    ]
    for node in nodes:
        tag, attrs = node["tag"], node["attrs"]
        if tag == "vc_custom_heading" and attrs.get("text"):
            counts["headings"] += 1
        if tag in ("vc_btn", "vc_button", "vc_button2") and _vc_link(attrs.get("link", "")).get("url"):
            counts["links"] += 1
        if tag == "vc_single_image" and (image := attrs.get("source_external_url") or attrs.get("image")):
            counts["images"] += 1
            if image.isdigit() and image not in (media or {}):
                rebuild.append({"type": tag, "reason": f"Missing attachment URL for ID {image}"})
        if tag in _TAGS_TO_REBUILD:
            rebuild.append({"type": tag, "reason": "Review this integration on the destination"})
    if skipped:
        rebuild.append({"type": "css", "reason": "Review unsupported or unmatched source CSS", "count": skipped})

    return SitePage(
        id=source_id or member, title=title, kind="content", member=member, route=route,
        document=WPBakeryParser(hooks, media, portable=True).parse_nodes(parsed), source_url=source_url,
        source_counts=counts, rebuild=rebuild, stylesheet=stylesheet, media_queries=media_queries,
    )


def _load_wxr(path: Path, global_css: str, member: str) -> list[SitePage]:
    xml = path.read_bytes()
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", xml.replace(b"\0", b""), flags=re.I):
        raise ValueError("WordPress exports must not contain XML entity declarations")
    root = ElementTree.fromstring(xml)
    if root.tag != "rss" or root.find("channel/{*}wxr_version") is None:
        raise ValueError(f"Expected a WordPress WXR export in {member}")
    items = root.findall("channel/item")
    attachments = {
        item.findtext("{*}post_id", ""): {
            "url": item.findtext("{*}attachment_url", ""),
            "alt": _meta(item).get("_wp_attachment_image_alt", ""),
        }
        for item in items if item.findtext("{*}post_type") == "attachment"
        and item.findtext("{*}attachment_url")
    }
    pages = []
    for item in items:
        content = item.findtext(_ENCODED, "")
        if not re.search(r"\[vc_\w+", content):
            continue
        if item.findtext("{*}post_type") not in ("post", "page"):
            continue
        url = item.findtext("link", "")
        title = item.findtext("title", "") or "WPBakery page"
        slug = item.findtext("{*}post_name", "") or slugify(title)
        permalink = urlsplit(url)
        plain = set(parse_qs(permalink.query)) & {"p", "page_id"}
        route = permalink.path if permalink.path and not plain else f"/{slug}/"
        meta = _meta(item)
        css = [global_css, *(meta.get(key, "") for key in _POST_CSS)]
        pages.append(_page(member, title, route, content, css, url, attachments,
                           item.findtext("{*}post_id", "")))
    return pages


def load_wpbakery_site(path: Path) -> SiteExport:
    """Accept WXR or saved shortcodes with optional generated CSS beside them."""
    root = path if path.is_dir() else path.parent
    shared = root / "wpbakery.css"
    global_css = shared.read_text(encoding="utf-8-sig") if shared.is_file() else ""
    extensions = {".xml", ".txt", ".html"}
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in extensions) if path.is_dir() else [path]
    pages = []
    for file in files:
        member = file.relative_to(root).as_posix()
        suffix = file.suffix.lower()
        if suffix == ".xml":
            pages.extend(_load_wxr(file, global_css, member))
            continue
        if suffix not in extensions:
            raise ValueError("WPBakery expects WordPress WXR XML or a saved shortcode page")
        css = file.with_suffix(".css")
        local = css.read_text(encoding="utf-8-sig") if css.is_file() and css != shared else ""
        route = "/" if file.stem in {"index", "home"} and file.parent == root else f"/{Path(member).with_suffix('').as_posix()}/"
        pages.append(_page(member, file.stem, route, file.read_text(encoding="utf-8-sig"), (global_css, local)))
    format_name = "directory" if path.is_dir() else ("wordpress-wxr" if path.suffix.lower() == ".xml" else "shortcodes")
    return SiteExport("wpbakery", format_name, pages)
