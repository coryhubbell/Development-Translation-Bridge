"""Load a SiteOrigin layout JSON or the matching WordPress export."""

import json

from ..site_migration import SiteExport, slugify
from .siteorigin import DEFAULT_MOBILE_WIDTH, breakpoint_issue, decode_wxr_layout, make_page
from .wordpress_export import attachment_urls, post_meta, read_wxr
from .wordpress_site import wordpress_page_metadata


def load_siteorigin_site(path, mobile_width=None):
    width = mobile_width if mobile_width is not None else DEFAULT_MOBILE_WIDTH
    if not path.is_file():
        raise ValueError("SiteOrigin imports require a layout JSON or a WordPress WXR file")
    suffix = path.suffix.lower()
    if suffix == ".json":
        layout = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(layout, dict):
            raise ValueError("Expected a SiteOrigin layout object")
        title = layout.get("name")
        title = title.strip() if isinstance(title, str) and title.strip() else path.stem
        identifier = layout.get("id")
        slug = (slugify(identifier) if isinstance(identifier, str) else "") or slugify(title) or "siteorigin-page"
        page = make_page(layout, {}, slug, title, path.name, f"/{slug}/", mobile_width=width)
        pages, format_name = [page], "layout-json"
    elif suffix in (".xml", ".wxr"):
        items = read_wxr(path, path.name)
        media = attachment_urls(items)
        pages = []
        seen_ids = set()
        for item in items:
            if item.findtext("{*}post_type") not in {"page", "post"}:
                continue
            saved = post_meta(item).get("panels_data")
            if not saved:
                continue
            source_id, kind, title, route, source_url = wordpress_page_metadata(item, path.name)
            if source_id in seen_ids:
                raise ValueError(f"Duplicate SiteOrigin post ID {source_id}")
            seen_ids.add(source_id)
            pages.append(make_page(decode_wxr_layout(saved), media, source_id, title, path.name,
                                   route, kind=kind, url=source_url, mobile_width=width))
        format_name = "wordpress-wxr"
    else:
        raise ValueError("SiteOrigin imports require a layout JSON or a WordPress WXR file")
    issues = [breakpoint_issue(width, supplied=mobile_width is not None)] if pages else []
    return SiteExport("siteorigin", format_name, pages, issues=issues)
