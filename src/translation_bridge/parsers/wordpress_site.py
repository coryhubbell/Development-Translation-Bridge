"""Identify native WordPress content alongside an optional Site Editor export."""

from collections import Counter
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from ..site_migration import ContentInventory, SiteExport, SitePage
from .universal import UniversalDocument
from .wordpress_export import ENCODED_CONTENT, parse_wxr_channel


def load_wordpress_site(path: Path) -> SiteExport:
    """Keep the original import stream and index its editable posts and pages."""
    wxr = path.read_bytes()
    channel = parse_wxr_channel(wxr, path.name)
    items = channel.findall("item")
    pages = []
    page_ids = set()
    for item in items:
        kind = item.findtext("{*}post_type")
        if kind not in {"post", "page"}:
            continue
        source_id = item.findtext("{*}post_id", "")
        if not re.fullmatch(r"[1-9][0-9]*", source_id) or source_id in page_ids:
            raise ValueError(f"Invalid or duplicate WordPress post ID in {path.name}: {source_id!r}")
        page_ids.add(source_id)
        source_url = item.findtext("link", "")
        permalink = urlsplit(source_url)
        slug = item.findtext("{*}post_name", "") or f"{kind}-{source_id}"
        route = permalink.path or "/"
        if route == "/" or set(parse_qs(permalink.query)) & {"p", "page_id"}:
            route = f"/{slug}/"
        markup = item.findtext(ENCODED_CONTENT, "")
        pages.append(SitePage(
            id=source_id, title=item.findtext("title", ""), kind=kind, member=path.name,
            route=route, document=UniversalDocument(), source_url=source_url,
            source_counts=ContentInventory(markup).counts(), gutenberg_markup=markup,
        ))
    content_types = Counter(item.findtext("{*}post_type") for item in items)
    issues = []
    if content_types["attachment"]:
        issues.append({
            "type": "wordpress-attachments", "count": content_types["attachment"],
            "reason": "Enable attachment downloads during import and keep the source media URLs reachable.",
        })
    return SiteExport(
        framework="gutenberg", format="wordpress-wxr", pages=pages,
        version=channel.findtext("{*}wxr_version", ""), issues=issues, wordpress_wxr=wxr,
    )
