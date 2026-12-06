"""Read the native Elementor website-template manifest and its per-post files."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import urlsplit
from zipfile import ZipFile

from .elementor import ElementorParser
from .elementor4 import _unwrap, atomic_element_type
from .elementor_kit_styles import KitStyles
from .export_archive import MAX_MEMBERS, MAX_UNCOMPRESSED_BYTES, checked_members
from ..site_migration import ContentInventory, SiteExport, SitePage, slugify, wordpress_selectors

_ID = re.compile(r"[a-zA-Z0-9_-]+")
_MEDIA_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".mp4", ".webm", ".mp3", ".ogg", ".woff", ".woff2"}
_REBUILD = {
    "e-component": "Resolve the reusable Atomic component and any overrides.",
    "e-form": "Rebuild form submission actions and integrations.",
    "form": "Rebuild form submission actions and integrations.",
    "loop-grid": "Recreate the Elementor query and loop template.",
    "loop-carousel": "Recreate the Elementor query and loop template.",
    "shortcode": "Reconnect the WordPress shortcode provider.",
}


def _object(value):
    return value if isinstance(value, dict) else {}


def _inventory(nodes):
    counts = Counter({"headings": 0, "links": 0, "images": 0, "legacy_elements": 0, "atomic_elements": 0})
    rebuild = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        atomic = atomic_element_type(node)
        kind = atomic or node.get("widgetType") or node.get("elType")
        counts["atomic_elements" if atomic else "legacy_elements"] += 1
        settings = _object(node.get("settings"))
        if kind in ("heading", "e-heading"):
            counts["headings"] += 1
        if kind in ("image", "e-image"):
            image = _object(_unwrap(settings.get("image")))
            counts["images"] += bool(_object(image.get("src") or image).get("url"))
        link = _object(_unwrap(settings.get("link")))
        counts["links"] += bool(link.get("destination") or link.get("url"))
        for field in ("editor", "paragraph", "html"):
            value = _unwrap(settings.get(field))
            if isinstance(value, str):
                counts.update(ContentInventory(value).counts())
        if isinstance(kind, str) and kind in _REBUILD:
            rebuild.append({"type": kind, "element": node.get("id", ""), "reason": _REBUILD[kind]})
        if settings.get("__globals__") or settings.get("__dynamic__"):
            rebuild.append({"type": "elementor-settings", "element": node.get("id", ""),
                            "reason": "Review legacy global styles or dynamic fields on the destination."})
        child_counts, child_rebuild = _inventory(node.get("elements") or [])
        counts.update(child_counts)
        rebuild.extend(child_rebuild)
    return dict(counts), rebuild


def _read_kit(names, read):
    def read_object(name):
        data = json.loads(read(name).decode("utf-8-sig")) if name in names else {}
        if not isinstance(data, dict):
            raise ValueError(f"Expected an object in Elementor member {name}")
        return data

    if "manifest.json" not in names:
        return None
    manifest = json.loads(read("manifest.json").decode("utf-8-sig"))
    if not isinstance(manifest, dict) or not manifest.get("elementor_version"):
        return None

    def definitions(directory):
        entries = {}
        for name in sorted(names):
            path = PurePosixPath(name)
            if path.parent.as_posix() == directory and path.suffix == ".json" and path.stem != "order":
                data = read_object(name)
                if data.get("id") != path.stem or not _ID.fullmatch(path.stem):
                    raise ValueError(f"Invalid Elementor style identifier in {name}")
                entries[path.stem] = data
        return entries

    classes = definitions("global-classes")
    if "global-classes/order.json" in names:
        order = json.loads(read("global-classes/order.json").decode("utf-8-sig"))
        if not isinstance(order, list):
            raise ValueError("Expected a list in Elementor global-classes/order.json")
        preferred = [_object(entry).get("id") for entry in order]
        classes = {key: classes[key] for key in [*preferred, *classes] if isinstance(key, str) and key in classes}
    elif "global-classes.json" in names:
        old_classes = read_object("global-classes.json")
        entries = {key: value for key, value in _object(old_classes.get("items")).items()
                   if _ID.fullmatch(key) and isinstance(value, dict)}
        classes = {key: entries[key] for key in [*(old_classes.get("order") or []), *entries]
                   if isinstance(key, str) and key in entries}

    settings = _object(read_object("site-settings.json").get("settings"))
    styles = KitStyles(_object(read_object("global-variables.json").get("data")), classes, definitions("default-styles"), settings)
    pages = []
    issues = list(styles.issues)
    content = _object(manifest.get("content"))
    home = str(manifest.get("site") or "").rstrip("/")
    parser = ElementorParser()

    def page(identifier, meta, kind, member):
        if not _ID.fullmatch(identifier) or member not in names:
            raise ValueError(f"Missing or invalid Elementor content member {member}")
        data = read_object(member)
        nodes = data.get("content")
        if not isinstance(nodes, list):
            raise ValueError(f"Expected an Elementor content list in {member}")
        document = parser.parse(data)
        if not document.elements:
            issues.append({"type": "elementor-empty-content", "member": member, "reason": "Review the empty source document."})
            return
        title = str(meta.get("title") or data.get("title") or identifier)
        source_url = str(meta.get("url") or "")
        permalink = urlsplit(source_url)
        slug = slugify(title) or identifier
        route = permalink.path or f"/{slug}/"
        aliases = ()
        placement = None
        if member.startswith("templates/"):
            route = f"/templates/{slugify(title) or 'layout'}-{identifier}/"
            placement = {"conditions": meta.get("conditions", []), "status": "review"}
        elif identifier.isdecimal():
            key = "page_id" if kind == "page" else "p"
            path = urlsplit(home).path.rstrip("/") + "/"
            aliases = (f"{path}?{key}={identifier}", f"{home}/?{key}={identifier}") if home else (f"/?{key}={identifier}",)
            if meta.get("show_on_front") or source_url == home + "/":
                route = "/"
            elif wordpress_selectors(permalink.query) == ((key, (identifier,)),):
                # Plain permalinks share a path, and distinct posts can share a title.
                route = f"/{slugify(title) or kind}-{identifier}/"
        stylesheet, media, rebuild = styles.apply([node for node in nodes if isinstance(node, dict)], document.elements)
        counts, source_rebuild = _inventory(nodes)
        if placement:
            rebuild.append({"type": "elementor-template", "reason": "Review Elementor template placement on the destination."})
        pages.append(SitePage(
            id=identifier, title=title, kind=kind, member=member, route=route,
            document=document, source_url=source_url, source_counts=counts, rebuild=source_rebuild + rebuild,
            stylesheet=stylesheet, media_queries=media, placement=placement, source_aliases=aliases,
        ))

    for post_type in ("page", "post"):
        for identifier, meta in _object(content.get(post_type)).items():
            page(identifier, _object(meta), post_type, f"content/{post_type}/{identifier}.json")
    for identifier, raw in _object(manifest.get("templates")).items():
        meta = _object(raw)
        kind = meta.get("doc_type") or meta.get("type")
        page(identifier, meta, kind if kind in ("header", "footer") else "template", f"templates/{identifier}.json")
    for post_type, entries in content.items():
        if post_type not in ("page", "post") and entries:
            issues.append({"type": "elementor-custom-content", "post_type": post_type, "reason": "Review this Elementor post type separately."})
    if any(_object(manifest.get("wp-content")).values()):
        issues.append({"type": "elementor-wordpress-content", "reason": "Review and import the kit's separate WordPress content exports."})
    if settings.get("custom_css"):
        issues.append({"type": "elementor-custom-css", "reason": "Review source site CSS and rebuild any destination rules."})
    assets = {name: read(name) for name in sorted(names)
              if name.startswith("wp-content/uploads/") and PurePosixPath(name).suffix.lower() in _MEDIA_EXTENSIONS}
    return SiteExport("elementor", "website-template", pages, str(manifest["elementor_version"]), styles.dependencies, issues, assets)


def load_elementor_kit(path: Path) -> SiteExport | None:
    """Load a native kit and leave legacy flat exports to the existing parser."""
    if path.is_file():
        with ZipFile(path) as archive:
            return _read_kit(checked_members(archive, "Elementor"), archive.read)
    base = path.resolve()
    files = {}
    total = 0
    for source in path.rglob("*"):
        if not source.is_file():
            continue
        if source.is_symlink() or not source.resolve().is_relative_to(base):
            raise ValueError(f"Invalid Elementor export file {source.relative_to(path)}")
        total += source.stat().st_size
        files[source.relative_to(path).as_posix()] = source
        if len(files) > MAX_MEMBERS or total > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("Elementor export exceeds the supported size")
    return _read_kit(files.keys(), lambda name: files[name].read_bytes())
