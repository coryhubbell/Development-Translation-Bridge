"""Bundle Bootstrap sites for local serving and report what cannot move offline."""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from importlib.resources import files as package_files
import json
from pathlib import Path, PurePosixPath
from posixpath import dirname, join, normpath, relpath
import re
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit, urlunsplit

from .converters.bootstrap import TARGET_CMS_VERSION
from .parsers.export_archive import MAX_MEMBERS, MAX_UNCOMPRESSED_BYTES
from .site_migration import ContentInventory


_BOOTSTRAP = f"bootstrap-{TARGET_CMS_VERSION}"
_ICONS = "fontawesome-6.5.1"
_VENDOR_ROOT = "assets/vendor"
_VENDOR_URLS = {
    f"https://cdn.jsdelivr.net/npm/bootstrap@{TARGET_CMS_VERSION}/dist/css/bootstrap.min.css": f"{_BOOTSTRAP}/bootstrap.min.css",
    f"https://cdn.jsdelivr.net/npm/bootstrap@{TARGET_CMS_VERSION}/dist/js/bootstrap.bundle.min.js": f"{_BOOTSTRAP}/bootstrap.bundle.min.js",
    "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css": f"{_ICONS}/css/all.min.css",
}
_MEDIA_EXTENSIONS = {
    ".avif", ".gif", ".ico", ".jpeg", ".jpg", ".pdf", ".png", ".svg", ".webp",
    ".mp3", ".mp4", ".m4a", ".ogg", ".ogv", ".wav", ".webm", ".vtt",
    ".otf", ".ttf", ".woff", ".woff2",
}
_RASTER_IMAGE_EXTENSIONS = (".avif", ".gif", ".jpeg", ".jpg", ".png", ".webp")
_SRCSET = re.compile(r"(data:[^\s]+|[^\s,]+)(?:\s+(\d+(?:\.\d+)?[whx]))?", re.I)
_CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)]*))\s*\)""", re.I)
_CSS_IMPORT = re.compile(r"@import\s+[^;{}]+;?", re.I)
_SOURCE_MAP = re.compile(rb"/\*# sourceMappingURL=[^*]*\*/|(?m:^[ \t]*//# sourceMappingURL=[^\r\n]*\r?$)")
_WP_QUERY = ("p", "page_id")
_SITE_ORIGIN = "https://translation-bridge.invalid"


def _vendor_assets() -> dict[str, bytes]:
    root = package_files("translation_bridge") / "static_vendor"
    assets = {}
    for folder in (_BOOTSTRAP, _ICONS):
        for item in (root / folder).iterdir():
            children = ((f"{item.name}/{child.name}", child) for child in item.iterdir()) if item.is_dir() else [(item.name, item)]
            for name, child in children:
                data = child.read_bytes()
                if name.endswith((".css", ".js")):
                    data = _SOURCE_MAP.sub(b"", data)
                assets[f"{_VENDOR_ROOT}/{folder}/{name}"] = data
    return assets


def _split(value: str):
    try:
        return urlsplit(value)
    except ValueError:
        return None


def _local_path(value: str) -> str | None:
    """Normalize a relative file path and reject traversal before reading."""
    value = unquote(value)
    if "\\" in value or "\x00" in value:
        return None
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        return None
    return path.as_posix()


def _route_key(parsed, *, host: str | None = None):
    query = parse_qs(parsed.query)
    selectors = tuple((key, tuple(query[key])) for key in _WP_QUERY if key in query)
    return (parsed.netloc.lower() if host is None else host, unquote(parsed.path).rstrip("/") or "/", selectors)


class _Anchors(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.ids = set()
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "a" and attrs.get("name"):
            self.ids.add(attrs["name"])

    handle_startendtag = handle_starttag


class _Routes:
    def __init__(self, pages, records, files):
        self.hosts = {urlsplit(_SITE_ORIGIN).netloc}
        self.targets = defaultdict(set)
        self.rules = defaultdict(set)
        self.anchors = {name: _Anchors(markup).ids for name, markup in files.items()}
        for page, record in zip(pages, records):
            output = record["output"]
            for reference in (page.route, page.source_url, *page.source_aliases):
                parsed = _split(reference)
                if not reference or parsed is None or parsed.scheme not in {"", "http", "https"}:
                    continue
                self.targets[_route_key(parsed)].add(output)
                self.targets[_route_key(parsed, host="")].add(output)
                local = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
                self.rules[local].add(output)
                if parsed.netloc:
                    self.hosts.add(parsed.netloc.lower())
                    self.rules[urlunsplit(parsed._replace(fragment=""))].add(output)

    def redirects(self):
        return [
            {"from": source, "to": "/" + next(iter(destinations)), "status": 301}
            for source, destinations in sorted(self.rules.items())
            if len(destinations) == 1 and source != "/" + next(iter(destinations))
        ]

    def link(self, value, page, output, checks):
        parsed = _split(value)
        if not value or value == "#" or parsed is None or parsed.scheme not in {"", "http", "https"}:
            return value
        if not parsed.path and not parsed.netloc and not parsed.query:
            destination = output
            query = ""
        else:
            base = page.source_url or _SITE_ORIGIN + page.route
            absolute = _split(urljoin(base, value))
            if absolute is None or (absolute.netloc and absolute.netloc.lower() not in self.hosts):
                return value
            key = _route_key(absolute)
            targets = self.targets.get(key) or self.targets.get(("", *key[1:]))
            destination = next(iter(targets)) if targets and len(targets) == 1 else None
            if destination is None and not targets and not key[2]:
                raw_path = unquote(parsed.path)
                candidate = (normpath(raw_path).lstrip("/") if raw_path.startswith("/")
                             else normpath(join(dirname(output), raw_path)))
                if candidate in self.anchors:
                    destination = candidate
            if destination is None:
                checks["missing_links"].add(value)
                return value
            query = parsed.query
            if key[2]:
                query = "&".join(part for part in query.split("&") if unquote(part.partition("=")[0]) not in _WP_QUERY)
        checks["verified_links"] += 1
        if parsed.fragment and parsed.fragment.lower() != "top":
            if unquote(parsed.fragment) in self.anchors[destination]:
                checks["verified_anchors"] += 1
            else:
                checks["missing_anchors"].add(value)
        relative = relpath(destination, dirname(output)) if destination != output or parsed.path or parsed.netloc else ""
        return urlunsplit(("", "", relative, query, parsed.fragment))


class _Media:
    def __init__(self, embedded, root):
        self.embedded = embedded
        self.root = root.resolve(strict=True) if root is not None else None
        if self.root is not None and not self.root.is_dir():
            raise ValueError("--asset-dir must be a directory")
        self.copied = {}
        self.files_read = {}
        self.size = 0

    def _mirror_file(self, name, extensions=_MEDIA_EXTENSIONS):
        if self.root is None or name is None or PurePosixPath(name).suffix.lower() not in extensions:
            return None
        try:
            path = (self.root / name).resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        if path.is_relative_to(self.root) and path.suffix.lower() in extensions and path.is_file():
            return path
        return None

    def _extensionless_image_file(self, host_path):
        if PurePosixPath(host_path).suffix:
            return None
        matches = [
            path for extension in _RASTER_IMAGE_EXTENSIONS
            if (path := self._mirror_file(host_path + extension, _RASTER_IMAGE_EXTENSIONS)) is not None
        ]
        return matches[0] if len(matches) == 1 else None

    def _copy(self, path):
        if path is None:
            return None
        if path not in self.files_read:
            if len(self.files_read) >= MAX_MEMBERS or self.size + path.stat().st_size > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("Local media exceed the static package size or file limit")
            data = path.read_bytes()
            self.size += len(data)
            key = f"assets/media/{sha256(data).hexdigest()}{path.suffix.lower()}"
            self.files_read[path] = key
            self.copied[key] = data
        return self.files_read[path]

    def asset(self, value, page, output, checks, *, required=True, allow_extensionless_image=False):
        if not value or value.startswith("#") or value.lower().startswith("data:"):
            return value
        parsed = _split(value)
        if parsed is None or parsed.scheme not in {"", "http", "https"}:
            if required:
                checks["unbundled_assets"].add(value)
            return None
        path = parsed.path.lstrip("/")
        name = _local_path(path)
        relative = None
        if not parsed.netloc and not parsed.path.startswith("/"):
            relative = _local_path(normpath(join(dirname(output), path)))
        embedded = next((key for key in (name, relative) if key in self.embedded and not parsed.netloc), None)
        if embedded is None:
            source = _split(urljoin(page.source_url or page.route, value))
            contextual = _local_path(source.path.lstrip("/")) if source else None
            host_path = _local_path(f"{source.hostname}/{contextual}") if source and source.hostname and contextual else None
            # Prefer relative-to-source media and host-specific mirrors. A plain
            # path also works for an exported upload directory from one site.
            candidates = (host_path, contextual, name, relative)
            mirror_file = next(
                (path for candidate in candidates if (path := self._mirror_file(candidate)) is not None),
                None,
            )
            # Some image services use suffixless URLs. Only infer a raster
            # extension from a unique file in the source host's mirror.
            if (
                allow_extensionless_image and mirror_file is None
                and parsed.netloc and host_path and not parsed.path.endswith("/")
            ):
                mirror_file = self._extensionless_image_file(host_path)
            embedded = self._copy(mirror_file)
        if embedded is None:
            if required:
                checks["unbundled_assets"].add(value)
            return None
        checks["media"].add(embedded)
        return urlunsplit(("", "", relpath(embedded, dirname(output)), parsed.query, parsed.fragment))


class _OfflineHTML(HTMLParser):
    def __init__(self, routes, media, page, output):
        super().__init__(convert_charrefs=False)
        self.routes, self.media, self.page, self.output = routes, media, page, output
        self.parts = []
        self.in_style = False
        self.checks = {
            "verified_links": 0, "verified_anchors": 0, "missing_links": set(),
            "missing_anchors": set(), "media": set(), "unbundled_assets": set(), "rebuild": set(),
        }

    def asset(self, value, *, allow_extensionless_image=False):
        return self.media.asset(
            value, self.page, self.output, self.checks, allow_extensionless_image=allow_extensionless_image,
        )

    def css(self, data):
        def remove_import(match):
            self.checks["rebuild"].add(match.group())
            return ""

        def rewrite(match):
            url = next(part for part in match.groups() if part is not None).strip()
            destination = self.asset(url, allow_extensionless_image=True)
            if destination is None:
                return "none"
            return f'url("{quote(destination, safe=":/?=&#%,;+@-._~")}")'

        return _CSS_URL.sub(rewrite, _CSS_IMPORT.sub(remove_import, data))

    def _rewrite_tag(self, tag, attrs):
        attributes = dict(attrs)
        source_attr = "href" if tag == "link" else "src"
        if tag in {"link", "script"} and (target := _VENDOR_URLS.get(attributes.get(source_attr))):
            attributes[source_attr] = relpath(f"{_VENDOR_ROOT}/{target}", dirname(self.output))
            # Package copies are local and omit development-only sourcemaps.
            attributes.pop("integrity", None)
            attributes.pop("crossorigin", None)
        elif tag == "script":
            attributes.pop("src", None)
            attributes["type"] = "application/x-devtb-source"
            self.checks["rebuild"].add("Custom script")
        elif tag == "base":
            attributes.pop("href", None)
        elif tag == "meta" and (attributes.get("http-equiv") or "").lower() == "refresh":
            attributes.pop("http-equiv", None)
            self.checks["rebuild"].add("Source page refresh")
        elif tag == "link" and not set((attributes.get("rel") or "").lower().split()) <= {"canonical", "alternate"}:
            value = attributes.pop("href", None)
            if value and (destination := self.asset(value)):
                attributes["href"] = destination
        elif tag in {"iframe", "object", "embed"}:
            for attr in ("src", "srcdoc", "data"):
                if attributes.pop(attr, None):
                    self.checks["rebuild"].add(f"Embedded {tag}")
        elif tag in {"a", "area"} and attributes.get("href"):
            value = attributes["href"]
            parsed = _split(value)
            destination = None
            if parsed and PurePosixPath(unquote(parsed.path)).suffix.lower() in _MEDIA_EXTENSIONS:
                destination = self.media.asset(value, self.page, self.output, self.checks, required=False)
            if destination:
                attributes["href"] = destination
                self.checks["verified_links"] += 1
            else:
                attributes["href"] = self.routes.link(value, self.page, self.output, self.checks)
            attributes.pop("ping", None)
        elif tag in {"img", "video", "audio", "source", "track", "input", "image", "use"}:
            for attr in ("src", "poster", "href", "xlink:href"):
                if attributes.get(attr):
                    is_image = tag in {"img", "image"} or attr == "poster" or (
                        tag == "input" and (attributes.get("type") or "").lower() == "image"
                    )
                    value = self.asset(attributes[attr], allow_extensionless_image=is_image)
                    if value is not None:
                        attributes[attr] = value
                    else:
                        del attributes[attr]
            if attributes.get("srcset"):
                values = []
                for match in _SRCSET.finditer(attributes["srcset"]):
                    url, descriptor = match.groups()
                    url = url.rstrip(",") if url.lower().startswith("data:") else url
                    if destination := self.asset(url, allow_extensionless_image=True):
                        values.append(f"{destination} {descriptor}" if descriptor else destination)
                if values:
                    attributes["srcset"] = ", ".join(values)
                else:
                    del attributes["srcset"]
        if attributes.get("style"):
            attributes["style"] = self.css(attributes["style"])
        for name in [name for name in attributes if name.startswith("on")]:
            del attributes[name]
            self.checks["rebuild"].add("Inline event handler")
        return attributes

    def _start(self, tag, attrs, ending):
        attributes = self._rewrite_tag(tag, attrs)
        self.in_style |= tag == "style"
        if attributes == dict(attrs):
            self.parts.append(self.get_starttag_text())
            return
        rendered = "".join(
            f' {key}="{escape(value, quote=True)}"' if value is not None else f" {key}"
            for key, value in attributes.items()
        )
        self.parts.append(f"<{tag}{rendered}{ending}>")

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, "")

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, " /")

    def handle_endtag(self, tag):
        self.in_style &= tag != "style"
        self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        self.parts.append(self.css(data) if self.in_style else data)

    def handle_comment(self, data):
        self.parts.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.parts.append(f"<!{decl}>")

    def handle_entityref(self, name):
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")

    def render(self, markup):
        self.feed(markup)
        self.close()
        return "".join(self.parts), {key: sorted(value) if isinstance(value, set) else value
                                     for key, value in self.checks.items()}


def build_static_package(site, files, records, report, asset_dir: Path | None):
    """Rewrite references and check the final deployable site without contacting source sites."""
    routes = _Routes(site.pages, records, files)
    media = _Media(site.assets, asset_dir)
    issues = []
    for page, record, result in zip(site.pages, records, report["pages"]):
        output = record["output"]
        files[output], checks = _OfflineHTML(routes, media, page, output).render(files[output])
        result["offline"] = checks
        result["unresolved_links"] = checks["missing_links"]
        result["remote_images"] = [url for url in result["remote_images"] if url in checks["unbundled_assets"]]
        counts = ContentInventory(files[output]).counts()
        result["generated_counts"] = counts
        result["shortfalls"] = {
            key: expected - counts[key] for key, expected in result["source_counts"].items()
            if key in counts and expected > counts[key]
        }
        if checks["missing_anchors"] or checks["unbundled_assets"] or checks["rebuild"]:
            issues.append({"type": "offline", "output": output, "reason": "Review the offline checks for this page."})

    redirects = routes.redirects()
    collisions = sorted(source for source, targets in routes.rules.items() if len(targets) > 1)
    if collisions:
        issues.append({"type": "ambiguous-redirects", "sources": collisions, "reason": "More than one page uses this source URL."})
    vendor = _vendor_assets()
    package = vendor | media.copied
    package["redirects.json"] = (json.dumps({"schema_version": 1, "redirects": redirects}, indent=2) + "\n").encode()
    details = {
        "redirects": "redirects.json", "redirect_count": len(redirects), "bootstrap": TARGET_CMS_VERSION,
        "assets": sorted(vendor.keys() | media.copied.keys() | site.assets.keys()),
    }
    return package, details, issues
