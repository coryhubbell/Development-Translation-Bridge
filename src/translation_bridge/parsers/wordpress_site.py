"""Identify native WordPress content alongside an optional Site Editor export."""

from collections import Counter
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from ..site_migration import ContentInventory, SiteExport, SitePage
from .universal import UniversalDocument
from .wordpress_export import ENCODED_CONTENT, attachment_urls, parse_wxr_channel, post_meta


def wordpress_page_metadata(item, member):
    kind = item.findtext("{*}post_type")
    source_id = item.findtext("{*}post_id", "")
    if not re.fullmatch(r"[1-9][0-9]*", source_id):
        raise ValueError(f"Invalid or duplicate WordPress post ID in {member}: {source_id!r}")
    source_url = item.findtext("link", "")
    permalink = urlsplit(source_url)
    slug = item.findtext("{*}post_name", "") or f"{kind}-{source_id}"
    route = permalink.path or "/"
    if route == "/" or set(parse_qs(permalink.query)) & {"p", "page_id"}:
        route = f"/{slug}/"
    return source_id, kind, item.findtext("title", ""), route, source_url


def load_wordpress_site(path: Path) -> SiteExport:
    """Keep the original import stream and index its editable posts and pages."""
    from . import breakdance
    from .siteorigin import DEFAULT_MOBILE_WIDTH, breakpoint_issue, decode_wxr_layout, is_widget_mirror, render_layout

    wxr = path.read_bytes()
    channel = parse_wxr_channel(wxr, path.name)
    items = channel.findall("item")
    pages = []
    page_ids = set()
    issues = []
    media = attachment_urls(items)
    siteorigin = False
    breakdance_found = False
    for item in items:
        kind = item.findtext("{*}post_type")
        if kind not in {"post", "page"}:
            continue
        source_id, kind, title, route, source_url = wordpress_page_metadata(item, path.name)
        if source_id in page_ids:
            raise ValueError(f"Invalid or duplicate WordPress post ID in {path.name}: {source_id!r}")
        page_ids.add(source_id)
        markup = item.findtext(ENCODED_CONTENT, "")
        stylesheet, queries, rebuild = "", [], []
        meta = post_meta(item)
        saved = meta.get("panels_data")
        if breakdance.META_KEY in meta:
            breakdance_found = True
            if markup.strip():
                rebuild = [breakdance.layout_issue(has_content=True)]
            else:
                try:
                    nodes = breakdance.decode_layout(meta[breakdance.META_KEY])
                    markup, stylesheet, queries, rebuild = breakdance.render_layout(nodes, media)
                except ValueError:
                    rebuild = [breakdance.layout_issue(has_content=False)]
                    markup = "<p>Review the original Breakdance layout before completing this import.</p>"
                markup = f"<!-- wp:html -->\n{markup}\n<!-- /wp:html -->"
        elif saved and (not markup.strip() or is_widget_mirror(markup)):
            try:
                markup, stylesheet, queries, rebuild = render_layout(decode_wxr_layout(saved), media)
            except ValueError:
                rebuild = [{"type": "siteorigin-layout", "reason": "SiteOrigin metadata could not be converted. Review the original WordPress content."}]
            else:
                markup = f"<!-- wp:html -->\n{markup}\n<!-- /wp:html -->"
                siteorigin = True
        elif "[siteorigin_widget " in markup:
            rebuild = [{"type": "siteorigin-layout", "reason": "Review SiteOrigin shortcodes in mixed content or without matching panels_data."}]
        pages.append(SitePage(
            id=source_id, title=title, kind=kind, member=path.name,
            route=route, document=UniversalDocument(), source_url=source_url,
            source_counts=ContentInventory(markup).counts(), gutenberg_markup=markup,
            stylesheet=stylesheet, media_queries=queries, rebuild=rebuild,
        ))
    if siteorigin:
        issues.append(breakpoint_issue(DEFAULT_MOBILE_WIDTH))
    if breakdance_found:
        issues.append(breakdance.globals_issue())
    content_types = Counter(item.findtext("{*}post_type") for item in items)
    if content_types["attachment"]:
        issues.append({
            "type": "wordpress-attachments", "count": content_types["attachment"],
            "reason": "Enable attachment downloads during import and keep the source media URLs reachable.",
        })
    return SiteExport(
        framework="gutenberg", format="wordpress-wxr", pages=pages,
        version=channel.findtext("{*}wxr_version", ""), issues=issues, wordpress_wxr=wxr,
    )
