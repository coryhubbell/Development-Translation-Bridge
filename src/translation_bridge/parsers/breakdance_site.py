"""Load a native Breakdance layout JSON or the matching WordPress export."""

from .breakdance import META_KEY, decode_layout, globals_issue, make_page
from .wordpress_export import attachment_urls, parse_wxr_channel, post_meta
from .wordpress_site import wordpress_page_metadata
from ..site_migration import SiteExport, slugify


def load_breakdance_site(path):
    if not path.is_file():
        raise ValueError("Breakdance imports require a layout JSON or a WordPress WXR file")
    suffix = path.suffix.lower()
    if suffix == ".json":
        nodes = decode_layout(path.read_text(encoding="utf-8-sig"))
        slug = slugify(path.stem) or "breakdance-page"
        page = make_page(nodes, {}, slug, path.stem, path.name, f"/{slug}/")
        return SiteExport("breakdance", "layout-json", [page], issues=[globals_issue()])
    if suffix not in {".xml", ".wxr"}:
        raise ValueError("Breakdance imports require a layout JSON or a WordPress WXR file")
    wxr = path.read_bytes()
    channel = parse_wxr_channel(wxr, path.name)
    items = channel.findall("item")
    attachments = attachment_urls(items)
    pages, ids = [], set()
    for item in items:
        if item.findtext("{*}post_type") not in {"page", "post"}:
            continue
        meta = post_meta(item)
        if META_KEY not in meta:
            continue
        source_id, kind, title, route, url = wordpress_page_metadata(item, path.name)
        if source_id in ids:
            raise ValueError(f"Duplicate Breakdance post ID {source_id}")
        ids.add(source_id)
        nodes = decode_layout(meta[META_KEY])
        pages.append(make_page(nodes, attachments, source_id, title, path.name, route, kind=kind, url=url))
    return SiteExport("breakdance", "wordpress-wxr", pages, issues=[globals_issue()], wordpress_wxr=wxr)
