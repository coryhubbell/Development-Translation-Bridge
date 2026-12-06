"""Collect the local files and source IDs needed by a WordPress migration."""

from __future__ import annotations

import base64
from hashlib import sha256
from html.parser import HTMLParser
from importlib.resources import files
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import urljoin, urlsplit
from zipfile import ZipFile
from io import BytesIO

from .parsers import breakdance
from .parsers.export_archive import MAX_MEMBERS, MAX_UNCOMPRESSED_BYTES
from .parsers.wordpress_export import ENCODED_CONTENT, attachment_urls, parse_wxr_channel, post_meta
from .static_package import _CSS_URL, _SRCSET, _local_path


_IMAGE_TYPES = {
    "png": (b"\x89PNG\r\n\x1a\n", ".png"), "jpeg": (b"\xff\xd8\xff", ".jpg"),
    "gif": (b"GIF8", ".gif"), "webp": (b"RIFF", ".webp"),
}
_EXTENSIONS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp"}
_DATA_URL = re.compile(r"data:image/(png|jpeg|gif|webp);base64,", re.I)
_BLOCK = re.compile(r"<!--\s+wp:(?P<name>[a-z0-9/_-]+)\s+(?P<attrs>\{.*?\})\s+(?:/)?-->", re.S)
_TEMPLATES = {"templates", "parts", "block-templates", "block-template-parts"}
_HELPER = "translation-bridge-package-import"
_MAX_IMAGE_BYTES = 20 * 1024 * 1024


def _identity(value: str) -> str:
    return sha256(value.encode()).hexdigest()


class _References(HTMLParser):
    def __init__(self, markup: str):
        super().__init__()
        self.images = {}
        self.navigation = False
        self.feed(markup)
        self.close()
        for match in _BLOCK.finditer(markup):
            try:
                attrs = json.loads(match["attrs"])
            except ValueError:
                continue
            name = match["name"].removeprefix("core/")
            if name == "navigation" and type(attrs.get("ref")) is int:
                self.navigation = True
            elif name in {"navigation-link", "navigation-submenu"} and attrs.get("kind") == "post-type" and type(attrs.get("id")) is int:
                self.navigation = True
            elif name in {"image", "cover", "media-text", "site-logo"}:
                for key in ("url", "mediaUrl"):
                    if isinstance(attrs.get(key), str):
                        self.images.setdefault(attrs[key], "")

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"img", "source"}:
            if attrs.get("src"):
                self.images.setdefault(attrs["src"], attrs.get("alt") or "")
            for match in _SRCSET.finditer(attrs.get("srcset") or ""):
                self.images.setdefault(match[1].rstrip(","), "")
        elif tag == "video" and attrs.get("poster"):
            self.images.setdefault(attrs["poster"], "")
        for match in _CSS_URL.finditer(attrs.get("style") or ""):
            self.images.setdefault(next(part for part in match.groups() if part is not None).strip(), "")


class _Media:
    def __init__(self, bundled: dict, asset_dir: Path | None):
        self.bundled = bundled
        self.root = asset_dir.resolve(strict=True) if asset_dir else None
        if self.root and not self.root.is_dir():
            raise ValueError("--asset-dir must be a directory")
        self.records = {}
        self.data = {}
        self.missing = set()
        self.size = 0
        self.cache = {}

    def _read(self, url, absolute):
        inline = _DATA_URL.match(url)
        if inline:
            encoded = url[inline.end():]
            if len(encoded) <= _MAX_IMAGE_BYTES * 4 // 3 + 4:
                try:
                    return inline[1].lower(), base64.b64decode(encoded, validate=True)
                except ValueError:
                    pass
            return None, None
        try:
            parsed = urlsplit(absolute)
            original = urlsplit(url)
        except ValueError:
            return None, None
        if parsed.scheme not in {"", "http", "https"}:
            return None, None
        ext = _EXTENSIONS.get(PurePosixPath(parsed.path).suffix.lower())
        local = _local_path(parsed.path.lstrip("/"))
        raw = _local_path(original.path.lstrip("/"))
        if not ext or not local:
            return None, None
        if not original.netloc:
            for name in (raw, local):
                if name in self.bundled:
                    return ext, self.bundled[name]
        if self.root:
            host_path = _local_path(f"{parsed.hostname}/{local}") if parsed.hostname else None
            for candidate in (host_path, local, raw):
                if candidate:
                    resolved = (self.root / candidate).resolve()
                    if (resolved.is_relative_to(self.root) and _EXTENSIONS.get(resolved.suffix.lower()) == ext
                            and resolved.is_file() and resolved.stat().st_size <= _MAX_IMAGE_BYTES):
                        return ext, resolved.read_bytes()
        return None, None

    def add(self, url, base, alt=""):
        try:
            absolute = urljoin(base, url)
        except ValueError:
            return None
        if absolute in self.cache:
            key = self.cache[absolute]
            if key and alt and not self.records[key]["alt"]:
                self.records[key]["alt"] = alt
            return key
        kind, data = self._read(url, absolute)
        if not data or len(data) > _MAX_IMAGE_BYTES or not data.startswith(_IMAGE_TYPES[kind][0]) or (
            kind == "webp" and data[8:12] != b"WEBP"
        ):
            self.missing.add("unsupported embedded image" if url.startswith("data:") else url)
            self.cache[absolute] = None
            return None
        key = sha256(data).hexdigest()
        if key not in self.records:
            self.size += len(data)
            if self.size > MAX_UNCOMPRESSED_BYTES or len(self.records) >= MAX_MEMBERS:
                raise ValueError("WordPress media exceed the bundle size or file limit")
            self.records[key] = {"extension": _IMAGE_TYPES[kind][1], "alt": alt}
            self.data[key] = data
        if alt and not self.records[key]["alt"]:
            self.records[key]["alt"] = alt
        self.cache[absolute] = key
        return key

    def bindings(self, references, base):
        result = {}
        for url, alt in references.images.items():
            if url and not url.startswith("#") and (key := self.add(url, base, alt)):
                result[_identity(url)] = key
                result[_identity(urljoin(base, url))] = key
        return result


def _breakdance_bindings(nodes, media, attachments, base):
    ids, urls = {}, {}
    for image in breakdance.local_image_objects(nodes):
        identifier = breakdance.source_attachment_id(image)
        url = image.get("url")
        key = attachments.get(identifier)
        if not key and isinstance(url, str) and url.strip():
            alt = image.get("alt")
            key = media.add(url, base, alt if isinstance(alt, str) else "")
        if key:
            if identifier:
                ids[identifier] = key
            if isinstance(url, str) and url:
                urls[_identity(url)] = key
    return {"ids": ids, "urls": urls}


def build_import_helper(wxr, theme_name, theme_zip, bundled, asset_dir, zip_files):
    """Keep the original WXR and theme files and bundle a scoped import helper."""
    channel = parse_wxr_channel(wxr, "WordPress package")
    base = channel.findtext("{*}base_blog_url") or channel.findtext("link", "")
    items = channel.findall("item")
    media = _Media(bundled, asset_dir)
    attachment_map = {}
    for identifier, item in attachment_urls(items).items():
        if re.fullmatch(r"[1-9][0-9]*", identifier) and (key := media.add(item["url"], base, item["alt"])):
            attachment_map[identifier] = key

    posts = {}
    breakdance_posts = {}
    navigation = False
    for item in items:
        identifier = item.findtext("{*}post_id", "")
        if not re.fullmatch(r"[1-9][0-9]*", identifier) or item.findtext("{*}post_type") in {"attachment", "nav_menu_item"}:
            continue
        markup = item.findtext(ENCODED_CONTENT, "")
        page_url = item.findtext("link") or base
        metadata = post_meta(item)
        if breakdance.META_KEY in metadata:
            try:
                nodes = breakdance.decode_layout(metadata[breakdance.META_KEY])
            except ValueError:
                pass  # The layout preflight already reports a malformed document.
            else:
                breakdance_posts[identifier] = _breakdance_bindings(nodes, media, attachment_map, page_url)
        references = _References(markup)
        bindings = media.bindings(references, page_url)
        if bindings:
            posts[identifier] = bindings
        navigation |= references.navigation

    templates = {}
    slug = theme_name.removesuffix(".zip")
    with ZipFile(BytesIO(theme_zip)) as theme:
        for member in theme.namelist():
            relative = PurePosixPath(member.removeprefix(slug + "/"))
            if len(relative.parts) != 2 or relative.parts[0] not in _TEMPLATES or relative.suffix != ".html":
                continue
            raw = theme.read(member)
            references = _References(raw.decode("utf-8"))
            bindings = media.bindings(references, base)
            if bindings or references.navigation:
                templates[relative.as_posix()] = {"media": bindings, "digest": sha256(raw).hexdigest()}
            navigation |= references.navigation

    issues = []
    if media.missing:
        issues.append({"type": "wordpress-unbundled-media", "urls": sorted(media.missing),
                       "reason": "Supply these images in a local media mirror or transfer them separately."})
    if not (media.records or navigation or breakdance_posts):
        return {}, {}, issues
    manifest = {"wxr": sha256(wxr).hexdigest(), "theme": slug, "base": base, "posts": posts,
                "templates": templates, "attachments": attachment_map, "media": media.records}
    runtime = files("translation_bridge") / "wordpress_runtime"
    modules = ["translation-bridge-package-import.php", "content.php", "wxr.php", "breakdance.php"]
    helpers = {name: (runtime / name).read_bytes() for name in modules}
    if breakdance_posts:
        manifest["breakdance"] = breakdance_posts
    def protected_data(data):
        return b"<?php\nif (!defined('ABSPATH')) { exit; }\nreturn '" + base64.b64encode(data) + b"';\n"
    helpers["manifest.php"] = protected_data(json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode())
    helpers.update({f"media/{key}.php": protected_data(data) for key, data in media.data.items()})
    filename = f"wordpress/{_HELPER}.zip"
    details = {"import_helper": filename, "localized_images": len(media.records), "navigation_remapping": navigation}
    return {filename: zip_files(_HELPER, helpers)}, details, issues
