"""Read native Kadence block content and WordPress pattern exports."""

import json
from pathlib import Path

from .blocks import parse_block_markup
from .kadence import KadenceParser, portable_styles
from ..site_migration import ContentInventory, SiteExport, SitePage, slugify


def _page(file: Path, member: str) -> SitePage:
    content = file.read_text(encoding="utf-8-sig")
    title = file.stem
    kind = "content"
    if file.suffix.lower() == ".json":
        pattern = json.loads(content)
        if not isinstance(pattern, dict) or pattern.get("__file") != "wp_block":
            raise ValueError(f"Expected a WordPress pattern export in {member}")
        title = str(pattern.get("title") or title)
        content = pattern.get("content")
        kind = "pattern"
    if not isinstance(content, str) or "<!-- wp:kadence/" not in content:
        raise ValueError(f"No Kadence block markup found in {member}")

    counts = ContentInventory(content).counts()
    rebuild = []
    stylesheet = {}
    media_queries = {}

    def inspect(blocks):
        for block in blocks:
            for _, query, rule in portable_styles(block):
                stylesheet[rule] = None
                if query:
                    media_queries[query] = None
            name = block.get("blockName") or ""
            attrs = block.get("attrs") or {}
            if name == "kadence/singlebtn" and attrs.get("link"):
                if not ContentInventory(block.get("innerHTML") or "").links:
                    counts["links"] += 1
            if name in ("kadence/posts", "kadence/query", "kadence/advanced-form", "kadence/form"):
                rebuild.append({"element": str(attrs.get("uniqueID") or ""), "type": name,
                                "reason": "Reconnect the dynamic query or form on the destination"})
            inspect(block.get("innerBlocks", []))

    inspect(parse_block_markup(content))
    relative = Path(member).with_suffix("")
    route = "/" + "/".join(slugify(part) for part in relative.parts) + "/"
    if route in ("/index/", "/home/"):
        route = "/"
    return SitePage(member, title, kind, member, route, KadenceParser(portable=True).parse(content),
                    source_counts=counts, rebuild=rebuild, stylesheet="\n".join(stylesheet),
                    media_queries=list(media_queries))


def load_kadence_site(path: Path) -> SiteExport:
    supported_extensions = {".html", ".txt", ".json"}
    if path.is_dir():
        files = sorted(
            file for file in path.rglob("*")
            if file.is_file() and file.suffix.lower() in supported_extensions
        )
        pages = [_page(file, file.relative_to(path).as_posix()) for file in files]
        return SiteExport("kadence", "block-directory", pages)
    extension = path.suffix.lower()
    if extension not in supported_extensions:
        raise ValueError("Kadence site input must be block HTML, a WordPress pattern JSON, or a directory")
    format_name = "pattern-json" if extension == ".json" else "block-html"
    return SiteExport("kadence", format_name, [_page(path, path.name)])
