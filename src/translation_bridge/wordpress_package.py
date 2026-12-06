"""Prepare native WordPress imports from the site migration output."""

from __future__ import annotations

from html import escape, unescape
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import stat
from urllib.parse import parse_qs, unquote, urlsplit, urlunsplit
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

from .parsers.export_archive import MAX_UNCOMPRESSED_BYTES, checked_members
from .parsers.wordpress_export import parse_wxr_channel
from .site_migration import SiteExport, _HREF, slugify
from .wordpress_media import build_import_helper


_ORIGIN = "https://translation-bridge.invalid"
_THEME_SLUG = "translation-bridge-migration"
_BUTTON_BLOCK = re.compile(r'(<!--\s+wp:button\s+)(\{[^\n]*?\})(\s+-->)')
_TEMPLATE_DYNAMIC = {
    "post-title": '<!-- wp:post-title {"level":1} /-->',
    "post-content": '<!-- wp:post-content /-->',
    "featured-image": '<!-- wp:post-featured-image /-->',
    "menu": '<!-- wp:navigation {"overlayMenu":"never"} -->\n<!-- wp:page-list /-->\n<!-- /wp:navigation -->',
}
_NAMESPACES = {
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "excerpt": "http://wordpress.org/export/1.2/excerpt/",
    "wp": "http://wordpress.org/export/1.2/",
}

_NAVIGATION = """<!-- wp:navigation {"overlayMenu":"never"} -->
<!-- wp:page-list /-->
<!-- /wp:navigation -->
"""
_HEADER = "<!-- wp:site-title /-->\n\n" + _NAVIGATION
_FOOTER = "<!-- wp:site-title {\"level\":0} /-->\n"

_HEADER_PART = '<!-- wp:template-part {"slug":"header","tagName":"header"} /-->'
_FOOTER_PART = '<!-- wp:template-part {"slug":"footer","tagName":"footer"} /-->'
_PAGE_CONTENT = '<!-- wp:post-content {"layout":{"type":"constrained"}} /-->'
_POST_LIST = """<!-- wp:query {"query":{"inherit":true}} -->
<div class="wp-block-query"><!-- wp:post-template -->
<!-- wp:post-title {"isLink":true} /-->
<!-- wp:post-excerpt /-->
<!-- /wp:post-template --></div>
<!-- /wp:query -->"""


def _layout(content: str, header=_HEADER_PART, footer=_FOOTER_PART) -> str:
    return f"""{header}

<!-- wp:group {{"tagName":"main","layout":{{"type":"constrained"}}}} -->
<main class="wp-block-group">{content}</main>
<!-- /wp:group -->

{footer}
"""


def _theme_zip(slug: str, files: dict[str, bytes]) -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, content in sorted(files.items()):
            item = ZipInfo(f"{slug}/{name}")
            item.compress_type = ZIP_DEFLATED
            item.external_attr = 0o100644 << 16
            archive.writestr(item, content)
    return buffer.getvalue()


def _generated_theme(parts: dict[str, tuple[str, str]], templates: dict[str, str]) -> bytes:
    settings = {
        "version": 2,
        "settings": {"layout": {"contentSize": "760px", "wideSize": "1200px"}},
        "styles": {"spacing": {"blockGap": "1.25rem"}, "typography": {"fontFamily": "system-ui, sans-serif"}},
        "templateParts": [
            {"name": name, "title": name.replace("-", " ").title(), "area": area}
            for name, (area, _) in parts.items()
        ],
    }
    files = {
        "style.css": "/*\nTheme Name: Translation Bridge Migration\nVersion: 1.0.0\nRequires at least: 6.1\n"
                     "License: GPL-2.0-or-later\nText Domain: translation-bridge-migration\n*/\n",
        "theme.json": json.dumps(settings, indent=2) + "\n",
        "templates/index.html": _layout(_POST_LIST),
        "templates/page.html": _layout(_PAGE_CONTENT),
        "templates/single.html": _layout('<!-- wp:post-title {"level":1} /-->\n' + _PAGE_CONTENT),
    }
    files.update({f"parts/{name}.html": markup for name, (_, markup) in parts.items()})
    files.update({f"templates/{name}.html": markup for name, markup in templates.items()})
    return _theme_zip(_THEME_SLUG, {name: content.encode("utf-8") for name, content in files.items()})


def _assigned_templates(site, files, records, parts):
    by_id = {record["id"]: record["output"] for record in records}

    def markup(identifier):
        content = files[by_id[identifier]]
        for key, block in _TEMPLATE_DYNAMIC.items():
            marker = f'<!-- wp:html -->\n<p data-devtb-dynamic="{key}">WordPress supplies this content.</p>\n<!-- /wp:html -->'
            content = content.replace(marker, block)
        return content

    def part(area, identifier):
        if not identifier:
            return ""
        name = f"{area}-{slugify(identifier)}"
        parts[name] = (area, markup(identifier))
        return f'<!-- wp:template-part {{"slug":"{name}","tagName":"{area}"}} /-->'

    templates = {}
    for name, slots in site.wordpress_templates.items():
        body = slots.get("body")
        fallback = {
            "index": _POST_LIST,
            "page": _PAGE_CONTENT,
            "single": '<!-- wp:post-title {"level":1} /-->\n' + _PAGE_CONTENT,
        }.get(name, _POST_LIST)
        templates[name] = _layout(markup(body) if body else fallback,
                                  part("header", slots.get("header")), part("footer", slots.get("footer")))
    return templates


def _native_theme(path: Path) -> tuple[str, bytes, list[int], bool]:
    if not path.is_file() or path.suffix.lower() != ".zip":
        raise ValueError("Supply a Site Editor theme ZIP with --block-theme")
    if path.stat().st_size > MAX_UNCOMPRESSED_BYTES:
        raise ValueError("Block theme ZIP exceeds the supported size")
    data = path.read_bytes()
    try:
        with ZipFile(BytesIO(data)) as archive:
            checked_members(archive, "block theme")
            members = {}
            for entry in archive.infolist():
                name = entry.filename.rstrip("/")
                parsed = PurePosixPath(name)
                if name != parsed.as_posix() or ":" in name or stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError(f"Unsafe block theme ZIP member: {entry.filename}")
                if not entry.is_dir():
                    members[name] = entry
            roots = [
                member.removesuffix("style.css") for member in members
                if (member == "style.css" or ("/" in member and member.count("/") == 1 and member.endswith("/style.css")))
                and any(member.removesuffix("style.css") + folder + "/index.html" in members
                        for folder in ("templates", "block-templates"))
            ]
            if len(roots) != 1 or (roots[0] and any(not name.startswith(roots[0]) for name in members)):
                raise ValueError("Expected one block theme with style.css and an index template")
            stylesheet = archive.open(members[roots[0] + "style.css"]).read(8192).decode("utf-8-sig", errors="replace")
            if not re.search(r"^\s*(?:/\*\s*)?Theme Name:\s*\S", stylesheet, re.M | re.I):
                raise ValueError("Block theme style.css is missing its Theme Name header")
            if archive.testzip() is not None:
                raise ValueError("Block theme ZIP contains a damaged file")
            refs = []
            for name, entry in members.items():
                relative = name.removeprefix(roots[0])
                if relative.endswith(".html") and relative.split("/", 1)[0] in {
                    "templates", "parts", "block-templates", "block-template-parts",
                }:
                    markup = archive.read(entry).decode("utf-8", errors="replace")
                    refs.extend(re.findall(r'<!--\s+wp:navigation\s+\{[^}]*"ref"\s*:\s*(\d+)', markup))
            wrapped = not roots[0]
            if wrapped:
                text_domain = re.search(r"^\s*Text Domain:\s*([a-z0-9][a-z0-9_-]*)\s*$", stylesheet, re.M)
                slug = text_domain[1] if text_domain else slugify(path.stem) or "site-editor-theme"
                data = _theme_zip(slug, {name: archive.read(entry) for name, entry in members.items()})
            else:
                slug = roots[0].rstrip("/")
    except (BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ValueError(f"Could not read the block theme ZIP: {error}") from error
    return f"{slug}.zip", data, sorted(set(map(int, refs))), wrapped


def _generated_records(records: list[dict]) -> list[dict]:
    content = [record for record in records if record["kind"] in {"content", "page", "post"}]
    if not content:
        raise ValueError("WordPress packages require at least one post or page")
    assigned = {}
    for index, record in enumerate(content, 100):
        source_route = unquote(urlsplit(record["route"]).path).rstrip("/") or "/"
        if source_route in assigned:
            raise ValueError(f"WordPress pages share the same source route: {source_route}")
        assigned[source_route] = {"record": record, "id": index, "parts": [part for part in source_route.split("/") if part]}
    pages = []
    used = set()
    for route, item in sorted(assigned.items(), key=lambda pair: len(pair[1]["parts"])):
        parts = item["parts"]
        source_parent = "/" + "/".join(parts[:-1])
        parent = assigned.get(source_parent) if len(parts) > 1 else None
        slug = slugify(parts[-1] if parts and parent else "-".join(parts) if parts else "home") or f"page-{item['id']}"
        route_prefix = parent["path"] if parent else "/"
        path = f"{route_prefix}{slug}/"
        if path in used:
            slug = f"{slug}-{item['id']}"
            path = f"{route_prefix}{slug}/"
        used.add(path)
        item.update(path=path, slug=slug, parent=parent["id"] if parent else 0)
        pages.append(item)
    return sorted(pages, key=lambda page: page["id"])


def _reference_key(parsed) -> tuple:
    query = parse_qs(parsed.query)
    return parsed.scheme, parsed.netloc, parsed.path.rstrip("/") or "/", tuple(query.get("page_id", query.get("p", ())))


def _rewrite_links(markup: str, links: dict) -> str:
    def destination_url(value: str) -> str | None:
        if value.startswith("#"):
            return None
        parsed = urlsplit(value)
        key = _reference_key(parsed)
        destination = links.get(key)
        if destination is None:
            return None
        query = parsed.query
        if key[-1]:
            query = "&".join(part for part in query.split("&") if part.split("=", 1)[0] not in {"p", "page_id"})
        return urlunsplit(("https", "translation-bridge.invalid", destination, query, parsed.fragment))

    def rewrite_href(match: re.Match) -> str:
        url = destination_url(unescape(match["url"]))
        return f'href="{escape(url, quote=True)}"' if url else match[0]

    def rewrite_button(match: re.Match) -> str:
        try:
            attributes = json.loads(match[2])
        except json.JSONDecodeError:
            return match[0]
        source = attributes.get("url")
        if isinstance(source, str) and (url := destination_url(source)):
            attributes["url"] = url
            serialized = json.dumps(attributes, ensure_ascii=True, separators=(",", ":"))
            for character, escaped in (("--", r"\u002d\u002d"), ("<", r"\u003c"), (">", r"\u003e"), ("&", r"\u0026")):
                serialized = serialized.replace(character, escaped)
            return match[1] + serialized + match[3]
        return match[0]

    return _BUTTON_BLOCK.sub(rewrite_button, _HREF.sub(rewrite_href, markup))


def _add(parent, key, value):
    if ":" in key:
        prefix, key = key.split(":", 1)
        key = f"{{{_NAMESPACES[prefix]}}}{key}"
    ET.SubElement(parent, key).text = str(value)


def _generated_wxr(pages: list[dict], files: dict[str, str], links: dict) -> bytes:
    for prefix, uri in _NAMESPACES.items():
        ET.register_namespace(prefix, uri)
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    for key, value in {
        "title": "Translation Bridge migration", "link": _ORIGIN, "language": "en",
        "wp:wxr_version": "1.2", "wp:base_site_url": _ORIGIN, "wp:base_blog_url": _ORIGIN,
    }.items():
        _add(channel, key, value)
    author = ET.SubElement(channel, f"{{{_NAMESPACES['wp']}}}author")
    for key, value in {
        "wp:author_id": 1, "wp:author_login": "migration", "wp:author_email": "migration@translation-bridge.invalid",
        "wp:author_display_name": "Migration",
    }.items():
        _add(author, key, value)
    for entry in pages:
        record = entry["record"]
        item = ET.SubElement(channel, "item")
        url = _ORIGIN + entry["path"]
        for key, value in {
            "title": record["title"], "link": url, "dc:creator": "migration",
            "guid": url, "description": "", "content:encoded": _rewrite_links(files[record["output"]], links),
            "excerpt:encoded": "", "wp:post_id": entry["id"], "wp:post_date": "",
            "wp:post_date_gmt": "", "wp:comment_status": "closed", "wp:ping_status": "closed",
            "wp:post_name": entry["slug"], "wp:status": "draft", "wp:post_parent": entry["parent"],
            "wp:menu_order": 0, "wp:post_type": "post" if record["kind"] == "post" else "page",
            "wp:post_password": "", "wp:is_sticky": 0,
        }.items():
            _add(item, key, value)
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    parse_wxr_channel(xml, "generated content.xml")
    return xml


def build_wordpress_package(site: SiteExport, files: dict[str, str], records: list[dict], theme_path: Path | None,
                            asset_dir: Path | None = None):
    """Return the WordPress import files and report their contents."""
    issues = []
    parts = {"header": ("header", _HEADER), "footer": ("footer", _FOOTER)}
    homepage = None
    if site.wordpress_wxr is not None:
        wxr = site.wordpress_wxr
        content_mode = "native"
        if theme_path is None:
            issues.append({"type": "wordpress-theme", "reason": "Supply the Site Editor theme ZIP to preserve custom templates and styles."})
    else:
        pages = _generated_records(records)
        aliases = {record["output"]: page.source_aliases for page, record in zip(site.pages, records)}
        links = {}
        for page in pages:
            record = page["record"]
            for reference in (record["route"], record["source_url"], *aliases[record["output"]]):
                if reference:
                    links[_reference_key(urlsplit(reference))] = page["path"]
            if record["route"] == "/":
                homepage = page["slug"]
            record["wordpress_path"] = page["path"]
        wxr = _generated_wxr(pages, files, links)
        content_mode = "generated"
        if not site.wordpress_templates:
            for area in ("header", "footer"):
                named = [record for record in records if record["kind"] == area]
                for index, record in enumerate(named):
                    name = area if index == 0 else f"{area}-{slugify(record['title']) or index + 1}-{index + 1}"
                    parts[name] = (area, files[record["output"]])
                if len(named) > 1:
                    issues.append({"type": "wordpress-template-placement", "reason": f"Review placement for the additional {area} template parts."})
        if not site.wordpress_templates and any(record["kind"] not in {"header", "footer", "page", "post", "content"} for record in records):
            issues.append({"type": "wordpress-template-placement", "reason": "Other converted layouts remain in the HTML output. Assign or rebuild their template conditions in WordPress."})

    theme_mode = "native" if theme_path else "generated"
    theme_wrapped = False
    if theme_path:
        theme_name, theme_zip, navigation_refs, theme_wrapped = _native_theme(theme_path)
        if navigation_refs:
            issues.append({"type": "wordpress-navigation", "ids": navigation_refs,
                           "reason": "Use the import helper to map menu IDs available in the WXR. Review any unresolved source menus after import."})
    else:
        theme_name = f"{_THEME_SLUG}.zip"
        templates = _assigned_templates(site, files, records, parts)
        theme_zip = _generated_theme(parts, templates)

    helper_files, helper_details, helper_issues = build_import_helper(wxr, theme_name, theme_zip, site.assets, asset_dir, _theme_zip)
    issues.extend(helper_issues)
    guide = f"""# Import into WordPress

1. Upload and activate `{theme_name}` under Appearance → Themes. Use Site Editor exports from themes you trust.
"""
    if helper_files:
        helper_name = Path(helper_details["import_helper"]).name
        guide += (
            f"2. Install WordPress Importer 0.9.7 or later and install and activate `{helper_name}` under Plugins.\n"
            "3. Open Tools → Translation Bridge Import and select this package's `content.xml`. "
            "This adds bundled images to Media Library, rewrites imported references, and saves the affected Site Editor templates. "
            "The importer assigns content to the importing account. Unbundled images need a separate transfer.\n"
            "4. Review the results, then deactivate the import helper. The localized content remains on the site.\n"
        )
        next_step = 5
    else:
        guide += (
            "2. Under Tools → Import, run the official WordPress Importer with `content.xml`, "
            "map the content to your chosen author, and keep Rewrite URLs enabled.\n"
        )
        next_step = 3
    if content_mode == "generated":
        guide += f"{next_step}. Set Permalinks to Post name. Generated content arrives as drafts for editing and publishing.\n"
        if homepage:
            guide += f"{next_step + 1}. Select the published page with slug `{homepage}` as the static homepage in Settings → Reading.\n"
    else:
        if not helper_files:
            guide += "3. Enable attachment downloads during import if the original media is reachable. "
        else:
            guide += f"{next_step}. "
        guide += "Review permalink, homepage, and navigation settings against the source site.\n"
    if site.wordpress_wxr is not None and any(issue["type"] == "breakdance-settings" for issue in site.issues):
        guide += ("\nInstall the matching Breakdance version before reviewing the restored layouts. "
                  "Use Breakdance → Settings → Theme → Keep Theme while the package helper requires its matching theme. "
                  "Transfer global settings separately and review any unbundled images.\n")
    guide += "\nReview migration items in `../preflight.json`.\n"

    details = {
        "content": "wordpress/content.xml", "block_theme": f"wordpress/{theme_name}",
        "instructions": "wordpress/IMPORT.md", "content_mode": content_mode, "theme_mode": theme_mode,
        **helper_details,
    }
    if theme_wrapped:
        details["theme_wrapped"] = True
    return {
        **helper_files,
        details["content"]: wxr,
        details["block_theme"]: theme_zip,
        details["instructions"]: guide.encode("utf-8"),
    }, details, issues
