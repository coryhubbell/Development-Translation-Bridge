"""Read Thrive Architect landing-page and content ZIPs, WXR and saved HTML."""

from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from ..site_migration import ContentInventory, SiteExport, SitePage, slugify
from .export_archive import checked_members
from .php_serialized import read_php_data
from .portable_markup import portable_url
from .thrive import ThriveParser
from .wordpress_export import ENCODED_CONTENT, post_meta, read_wxr


_ARCHIVES = {
    "lp.json": ("lp.html", "landing-page"),
    "tve_content.json": ("tve_content.html", "content"),
}
_IMAGE_ID = re.compile(r"[a-f0-9]{32}", re.I)
_IMAGE_TOKEN = re.compile(r"\{\{img=(?P<id>[a-f0-9]{32})\}\}", re.I)
_THRIVE_HTML = re.compile(r'["\s](?:thrv_|tve_|tcb-flex-|tcb-button-)', re.I)
_TYPES = {
    "custom-code": "Review and reconnect source scripts or embeds",
    "lead-form": "Recreate the Thrive form, validation and submission routing",
    "element-event": "Recreate Thrive display and click actions",
    "builder-widget": "Reconnect this Thrive widget on the destination",
    "conditional-display": "Review the destination display conditions",
    "archive-image": "Resolve this image from the original Thrive export",
}


def _raster_extension(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    if data[4:12] == b"ftypavif":
        return ".avif"
    return ""


def _read_media(config, names, read):
    mapping, assets = {}, {}
    images = config.get("image_map")
    if not isinstance(images, dict):
        return mapping, assets
    for image_id in images:
        if not _IMAGE_ID.fullmatch(image_id):
            continue
        member = f"images/{image_id}.img_file"
        if member not in names:
            continue
        data = read(member)
        if extension := _raster_extension(data):
            path = f"assets/thrive/{sha256(data).hexdigest()[:24]}{extension}"
            mapping[image_id] = path
            assets[path] = data
    return mapping, assets


def _page(content, member, source_id, title, route, *, url="", kind="content", media=None, css="", placement=None):
    inventory = ContentInventory(content)
    counts = inventory.counts()
    counts["links"] = sum(bool(portable_url(link)) for link in inventory.links)
    media = media or {}
    prefix = "../" * max(0, len(PurePosixPath(route.strip("/")).parts) - 1)
    missing = sorted({match["id"] for match in _IMAGE_TOKEN.finditer(content) if match["id"] not in media})

    def image_url(match):
        path = media.get(match["id"])
        return prefix + path if path is not None else ""

    content = _IMAGE_TOKEN.sub(image_url, content)
    document, flagged = ThriveParser().parse_portable(content)
    if actions := len(inventory.links) - counts["links"]:
        flagged["element-event"] += actions
    rebuild = [
        {"type": name, "count": count, "reason": _TYPES.get(name, "Reconnect the source Thrive shortcode")}
        for name, count in sorted(flagged.items())
    ]
    if missing:
        rebuild.append({"type": "archive-image", "ids": missing, "reason": _TYPES["archive-image"]})
    if css:
        rebuild.append({"type": "css", "reason": "Review the exported Thrive CSS on the destination"})
    if placement is not None and kind != "landing-page":
        rebuild.append({"type": "layout-placement", "reason": "Reconnect the layout or trigger on the destination"})
    return SitePage(
        source_id, title, kind, member, route, document, source_url=url,
        source_counts=counts, rebuild=rebuild, placement=placement,
    )


def _section_html(section):
    if not isinstance(section, dict):
        return ""
    meta = section.get("meta_input")
    if isinstance(meta, dict):
        section = meta
    return section.get("tve_updated_post") or section.get("content") or ""


def _read_package(names, read, member, route):
    chosen = next((name for name in _ARCHIVES if name in names), None)
    if not chosen:
        raise ValueError(f"Expected lp.json or tve_content.json in {member}")
    html_name, kind = _ARCHIVES[chosen]
    if html_name not in names:
        raise ValueError(f"Missing {html_name} in {member}")
    config = json.loads(read(chosen).decode("utf-8-sig"))
    if not isinstance(config, dict):
        raise ValueError(f"Expected a Thrive export object in {member}/{chosen}")
    mapping, assets = _read_media(config, names, read)
    title = str(config.get("post_title") or Path(member).stem)
    content = read(html_name).decode("utf-8-sig")
    sections = config.get("sections")
    if isinstance(sections, dict):
        header = _section_html(sections.get("header"))
        footer = _section_html(sections.get("footer"))
        if header:
            content = f"<header>{header}</header>\n{content}"
        if footer:
            content = f"{content}\n<footer>{footer}</footer>"
    css = config.get("tve_custom_css") or config.get("tve_user_custom_css") or config.get("tve_globals")
    placement = None
    if kind == "landing-page":
        placement = {"type": kind, "template": config.get("tve_landing_page") or None}
    pages = [_page(content, f"{member}/{html_name}", member, title, route, kind=kind,
                   media=mapping, css=css, placement=placement)]
    lightboxes = config.get("lightbox")
    for item in sorted(names):
        path = PurePosixPath(item)
        if path.parent.as_posix() != "lightboxes" or path.suffix != ".html":
            continue
        settings = lightboxes.get(path.stem, {}) if isinstance(lightboxes, dict) else {}
        title = settings.get("post_title") if isinstance(settings, dict) else None
        slug = slugify(f"{Path(member).stem}-{path.stem}")
        pages.append(_page(
            read(item).decode("utf-8-sig"), f"{member}/{item}", f"{member}:{item}", title or f"Lightbox {path.stem}",
            f"/templates/lightbox/{slug}/", kind="lightbox", media=mapping,
            placement={"type": "lightbox", "original_id": path.stem},
        ))
    return pages, assets, str(config.get("tve_version") or ""), kind


def _load_archive(path, member, route):
    with ZipFile(path) as archive:
        names = checked_members(archive, "Thrive")
        return _read_package(names, archive.read, member, route)


def _load_wxr(path, member):
    for index, item in enumerate(read_wxr(path, member), 1):
        post_type = item.findtext("{*}post_type", "")
        if post_type in {"attachment", "revision", "nav_menu_item"}:
            continue
        meta = post_meta(item)
        content = meta.get("tve_updated_post", "")
        if re.match(r'^s:\d+:"', content):
            content = read_php_data(content.encode())
        if not isinstance(content, str) or not content.strip():
            content = item.findtext(ENCODED_CONTENT, "")
            if not _THRIVE_HTML.search(content):
                continue
        source_id = item.findtext("{*}post_id", "") or str(index)
        title = item.findtext("title", "") or f"Thrive page {source_id}"
        slug = slugify(item.findtext("{*}post_name", "") or title) or f"thrive-{source_id}"
        url = item.findtext("link", "")
        parsed = urlsplit(url)
        plain = set(parse_qs(parsed.query)) & {"p", "page_id"}
        route = parsed.path if parsed.path and not plain else f"/{slug}/"
        kind = "landing-page" if meta.get("tve_landing_page") else "content"
        placement = {"type": kind, "template": meta["tve_landing_page"]} if kind == "landing-page" else None
        if post_type in {"tcb_lightbox", "tcb_symbol"}:
            kind = "lightbox" if post_type == "tcb_lightbox" else "symbol"
            route = f"/templates/{kind}/{slug}/"
            placement = {"type": kind}
        yield _page(content, member, source_id, title, route, kind=kind, url=url, placement=placement,
                    css=meta.get("tve_custom_css") or meta.get("tve_user_custom_css", ""))


def load_thrive_site(path: Path) -> SiteExport:
    """Load Thrive Architect content, including its bundled raster images."""
    pages, assets, versions = [], {}, set()
    kind = ""
    unpacked = path.is_dir() and any((path / name).is_file() for name in _ARCHIVES)
    if unpacked:
        names = {file.relative_to(path).as_posix() for file in path.rglob("*") if file.is_file()}
        pages, assets, version, kind = _read_package(names, lambda name: (path / name).read_bytes(), path.name, "/")
        versions.add(version)
    else:
        extensions = {".zip", ".xml", ".html", ".htm"}
        root = path if path.is_dir() else path.parent
        files = sorted(f for f in root.rglob("*") if f.is_file() and f.suffix.lower() in extensions) if path.is_dir() else [path]
        for file in files:
            member = file.relative_to(root).as_posix()
            suffix = file.suffix.lower()
            route = "/" if not path.is_dir() else f"/{slugify(Path(member).with_suffix('').as_posix()) or 'page'}/"
            if suffix == ".zip":
                package_pages, package_assets, version, kind = _load_archive(file, member, route)
                pages.extend(package_pages)
                assets.update(package_assets)
                versions.add(version)
            elif suffix == ".xml":
                pages.extend(_load_wxr(file, member))
            elif suffix in {".html", ".htm"}:
                pages.append(_page(file.read_text(encoding="utf-8-sig"), member, member, file.stem, route))
            else:
                raise ValueError("Thrive Architect expects its ZIP export, WordPress WXR, or saved HTML")
    if unpacked or path.suffix.lower() == ".zip" and not path.is_dir():
        format_name = f"thrive-{kind}-archive"
    elif path.is_dir():
        format_name = "directory"
    else:
        format_name = "wordpress-wxr" if path.suffix.lower() == ".xml" else "thrive-html"
    versions.discard("")
    return SiteExport(
        "thrive", format_name, pages, version=next(iter(versions)) if len(versions) == 1 else "", assets=assets,
        issues=[{"type": "theme-styles", "reason": "Review Thrive styles, responsive overrides, and integrations"}],
    )
