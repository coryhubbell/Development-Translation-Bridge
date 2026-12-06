"""Portable site output and migration preflight for native exports."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
import json
from posixpath import relpath
import re
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, unquote, urljoin, urlsplit, urlunsplit

from .parsers.universal import UniversalDocument


@dataclass
class SitePage:
    id: str
    title: str
    kind: str
    member: str
    route: str
    document: UniversalDocument
    source_url: str = ""
    source_counts: dict = field(default_factory=dict)
    rebuild: list = field(default_factory=list)
    stylesheet: str = ""
    media_queries: list[str] = field(default_factory=list)
    placement: dict | None = None
    source_aliases: tuple[str, ...] = ()
    gutenberg_markup: str | None = None


@dataclass
class SiteExport:
    framework: str
    format: str
    pages: list[SitePage]
    version: str = ""
    dependencies: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    assets: dict[str, bytes] = field(default_factory=dict)
    wordpress_wxr: bytes | None = None
    template_assignments: list[dict] = field(default_factory=list)
    wordpress_templates: dict[str, dict[str, str]] = field(default_factory=dict)


class ContentInventory(HTMLParser):
    """Count visible headings and references in source or generated markup."""

    def __init__(self, markup: str):
        super().__init__()
        self.headings = 0
        self.links: list[str] = []
        self.images: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings += 1
        elif tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        elif tag == "img" and attrs.get("src"):
            self.images.append(attrs["src"])

    def counts(self) -> dict:
        return {"headings": self.headings, "links": len(self.links), "images": len(self.images)}


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _page_filename(page: SitePage) -> str:
    if page.gutenberg_markup is not None:
        return f"wordpress-content/{page.id}.html"
    if page.kind in {"header", "footer"} and page.placement is None:
        return f"templates/{slugify(page.title) or 'layout'}.html"
    if page.route == "/":
        return "index.html"
    parts = [slugify(part) for part in urlsplit(page.route).path.split("/") if part.strip("/")]
    return "/".join(part for part in parts if part) + ".html" if any(parts) else "page.html"


_HREF = re.compile(r"""(?<![\w:-])href=(?P<quote>["'])(?P<url>.*?)(?P=quote)""", re.I)
_WORDPRESS_QUERY_KEYS = ("p", "page_id")


def wordpress_selectors(query: str) -> tuple:
    params = parse_qs(query)
    return tuple((key, tuple(params[key])) for key in _WORDPRESS_QUERY_KEYS if key in params)


def without_wordpress_selectors(query: str) -> str:
    return "&".join(part for part in query.split("&")
                    if unquote(part.partition("=")[0]) not in _WORDPRESS_QUERY_KEYS)


def _reference_key(parsed) -> tuple:
    root = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    return root.rstrip("/") or "/", wordpress_selectors(parsed.query)


def _rewrite_site_links(markup: str, references: dict[tuple, str], output: str, base: str) -> str:
    def rewrite(match: re.Match) -> str:
        url = unescape(match["url"])
        parsed = urlsplit(url)
        if parsed.path or parsed.netloc:
            key = _reference_key(parsed)
        elif wordpress_selectors(parsed.query):
            key = _reference_key(urlsplit(urljoin(base, url)))
        else:
            return match[0]
        destination = references.get(key)
        if destination is None:
            return match[0]
        relative = relpath(destination, str(Path(output).parent))
        query = without_wordpress_selectors(parsed.query) if key[1] else parsed.query
        adjusted = urlunsplit(("", "", relative, query, parsed.fragment))
        return f'href="{escape(adjusted, quote=True)}"'

    return _HREF.sub(rewrite, markup)


def _prepare_output(site: SiteExport, target: str, converter, *, static_package=False) -> tuple[dict, dict, dict]:
    if not site.pages:
        raise ValueError("Export contains no convertible pages or templates")

    outputs = {_page_filename(page) for page in site.pages}
    if len(outputs) != len(site.pages):
        raise ValueError("Source pages map to the same output path")

    references = {}
    for page in site.pages:
        output = _page_filename(page)
        for ref in (page.route, page.source_url, *page.source_aliases):
            if ref and (page.kind not in {"header", "footer"} or page.placement is not None):
                references[_reference_key(urlsplit(ref))] = output

    files, records, preflight = {}, [], []
    for page in site.pages:
        output = _page_filename(page)
        if target == "gutenberg" and page.gutenberg_markup is not None:
            markup = page.gutenberg_markup
        else:
            if not page.document.elements:
                raise ValueError(f"Parser returned no elements for {page.member}")
            markup = converter.convert(page.document.to_dict())
            if not isinstance(markup, str) or not markup.strip():
                raise ValueError(f"Converter returned no {target} markup for {page.member}")
        if target == "bootstrap" and not static_package:
            markup = _rewrite_site_links(markup, references, output, page.source_url or page.route)
        if page.stylesheet:
            style = f"<style>\n{page.stylesheet}\n</style>"
            if target == "gutenberg":
                markup = f"<!-- wp:html -->\n{style}\n<!-- /wp:html -->\n\n{markup}"
            else:
                markup = markup.replace("</head>", style + "\n</head>", 1)
        generated = ContentInventory(markup)
        counts = generated.counts()
        shortfalls = {
            kind: expected - counts.get(kind, 0)
            for kind, expected in page.source_counts.items()
            if kind in counts and expected > counts[kind]
        }
        unresolved = sorted({
            url for url in generated.links
            if url.startswith("/") and not url.startswith("//")
            and _reference_key(urlsplit(url)) not in references
        })
        remote_images = sorted({url for url in generated.images if urlsplit(url).netloc})
        records.append({
            "id": page.id, "title": page.title, "kind": page.kind,
            "source": page.member, "route": page.route, "source_url": page.source_url,
            "output": output,
        })
        if page.placement is not None:
            records[-1]["placement"] = page.placement
        if page.stylesheet:
            records[-1]["style_delivery"] = "embedded"
        preflight.append({
            "id": page.id, "source": page.member, "source_counts": page.source_counts,
            "generated_counts": counts, "shortfalls": shortfalls, "rebuild": page.rebuild,
            "unresolved_links": unresolved, "remote_images": remote_images,
        })
        if page.placement is not None:
            preflight[-1]["placement"] = page.placement
        if page.media_queries:
            preflight[-1]["media_queries"] = page.media_queries
        files[output] = markup

    source = {"framework": site.framework, "format": site.format, "version": site.version or None}
    manifest = {"schema_version": 1, "source": source, "target": target, "pages": records,
                "dependencies": site.dependencies}
    report = {
        "schema_version": 1, "source": source, "target": target, "pages": preflight,
        "issues": list(site.issues), "dependencies": site.dependencies,
    }
    if site.assets:
        manifest["assets"] = sorted(site.assets)
        report["assets"] = sorted(site.assets)
    if site.template_assignments:
        manifest["template_assignments"] = report["template_assignments"] = site.template_assignments
    return files, manifest, report


def convert_site(
    site: SiteExport, target: str, converter, output: Path, dry_run=False, *,
    wordpress_package: bool = False, block_theme: Path | None = None,
    static_package: bool = False, asset_dir: Path | None = None,
) -> dict:
    """Convert in memory before publishing a new bundle with its two reports."""
    if static_package and target != "bootstrap":
        raise ValueError("Static packages require Bootstrap output")
    files, manifest, report = _prepare_output(site, target, converter, static_package=static_package)
    package_files = {}
    if wordpress_package:
        from .wordpress_package import build_wordpress_package

        if target != "gutenberg":
            raise ValueError("WordPress import packages require Gutenberg output")
        package_files, details, issues = build_wordpress_package(site, files, manifest["pages"], block_theme, asset_dir)
        manifest["wordpress_package"] = report["wordpress_package"] = details
        report["issues"].extend(issues)
    if static_package:
        from .static_package import build_static_package

        package_files, details, issues = build_static_package(site, files, manifest["pages"], report, asset_dir)
        manifest["static_package"] = report["static_package"] = details
        report["issues"].extend(issues)
    if dry_run:
        return report

    files["site-manifest.json"] = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    files["preflight.json"] = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    bundle = {name: content.encode("utf-8") for name, content in files.items()}
    if bundle.keys() & package_files.keys() or (bundle.keys() | package_files.keys()) & site.assets.keys():
        raise ValueError("Bundled media or package files conflict with a site output")
    bundle.update(package_files)
    bundle.update(site.assets)
    if output.exists():
        try:
            identical = output.is_dir() and all(
                (output / name).read_bytes() == content
                for name, content in bundle.items()
            )
        except OSError:
            identical = False
        if identical:
            return report
        if not output.is_dir() or any(output.iterdir()):
            raise ValueError(f"Output directory already contains files: {output}")

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".devtb-site-", dir=output.parent) as temporary:
        staged = Path(temporary) / "bundle"
        for name, content in bundle.items():
            file = staged / name
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes(content)
        staged.replace(output)
    return report
