"""Read Bricks template exports and Global Import / Export archives."""

from __future__ import annotations

import csv
from io import BytesIO
import json
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from .bricks import BricksParser
from .bricks_components import component_records, expand_components
from .export_archive import checked_members
from ..site_migration import ContentInventory, SiteExport, SitePage, slugify


GLOBAL_SCHEMA = "bricks/unified-global-transfer"
_REBUILD = {
    "form": "Rebuild submission, delivery, and form actions",
    "nav-menu": "Reconnect the WordPress menu",
    "nav-nested": "Rebuild menu interactions",
    "dropdown": "Rebuild dropdown interactions",
    "toggle": "Rebuild toggle interactions",
    "accordion-nested": "Rebuild accordion interactions",
    "tabs-nested": "Rebuild tab interactions",
    "code": "Review and rebuild custom code",
    "shortcode": "Reconnect the plugin shortcode",
}


def _json(archive: ZipFile, name: str) -> dict:
    data = json.loads(archive.read(name).decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected an object in {name}")
    return data


def _routes(archive: ZipFile, names: set[str]) -> dict[str, str]:
    if "routes.csv" not in names:
        return {}
    rows = csv.DictReader(archive.read("routes.csv").decode("utf-8-sig").splitlines())
    return {
        row["Template"]: row["Path"]
        for row in rows
        if row.get("Template") and row.get("Path", "").startswith("/")
        and not row["Path"].startswith("//") and not urlsplit(row["Path"]).netloc
    }


def _inventory(elements: list[dict]) -> tuple[dict, list]:
    counts = {"headings": 0, "links": 0, "images": 0, "elements": 0}
    rebuild = []

    def visit(element: dict):
        name = element.get("name") or "component"
        settings = element.get("settings") or {}
        if not isinstance(settings, dict):
            settings = {}
        counts["elements"] += 1
        text = settings.get("text", settings.get("content", ""))
        if isinstance(text, str):
            for key, count in ContentInventory(text).counts().items():
                counts[key] += count
        if name == "heading":
            counts["headings"] += 1
        link = settings.get("link")
        if isinstance(link, dict) and link.get("url"):
            counts["links"] += 1
        image = settings.get("image")
        if isinstance(image, dict) and image.get("url"):
            counts["images"] += 1
        reasons = []
        if name in _REBUILD:
            reasons.append(_REBUILD[name])
        if settings.get("hasLoop") or settings.get("query"):
            reasons.append("Reconnect the dynamic query")
        if settings.get("_conditions") or element.get("conditions"):
            reasons.append("Reconfigure display conditions")
        if not element.get("name"):
            reasons.append("Resolve the Bricks component instance and properties")
        for reason in reasons:
            rebuild.append({"element": str(element.get("id", "")), "type": name, "reason": reason})
        for child in element.get("children") or []:
            if isinstance(child, dict):
                visit(child)

    for element in elements:
        visit(element)
    return counts, rebuild


def _page(data: dict | list, member: str, routes: dict[str, str], item=None, components=None) -> SitePage:
    parser = BricksParser(portable=True)
    item = item or {}
    metadata = data if isinstance(data, dict) else {}
    title = str(metadata.get("title") or item.get("label") or Path(member).stem)
    name = str(metadata.get("name") or slugify(title))
    kind = str(metadata.get("type") or item.get("category") or metadata.get("templateType") or "content")
    route = routes.get(title) or f"/{slugify(name) or 'page'}/"
    elements = parser.extract_element_list(data)
    if not elements:
        raise ValueError(f"No Bricks template elements found in {member}")
    library = {**(components or {}), **component_records(metadata.get("components"))}
    elements, component_findings = expand_components(elements, library)
    counts, rebuild = _inventory(elements)
    rebuild.extend(component_findings)
    if kind in {"header", "footer", "error"}:
        rebuild.append({"type": kind, "reason": "Assign the converted template on the destination"})
    return SitePage(
        id=str(metadata.get("id") or item.get("id") or name),
        title=title, kind=kind, member=member, route=route,
        source_url=str(metadata.get("permalink") or ""),
        document=parser.parse(elements), source_counts=counts, rebuild=rebuild,
    )


def _read_archive(archive: ZipFile, routes: dict[str, str] | None = None) -> SiteExport:
    names = checked_members(archive, "Bricks")
    if "manifest.json" not in names:
        nested = sorted(name for name in names if name.endswith(".bricks.zip"))
        if len(nested) == 1 and routes is None:
            with ZipFile(BytesIO(archive.read(nested[0]))) as inner:
                return _read_archive(inner, _routes(archive, names))
        templates = sorted(name for name in names if name.endswith(".json") and not name.startswith("__MACOSX/"))
        if not templates:
            raise ValueError("Bricks ZIP has no manifest or template JSON files")
        pages = [
            _page(json.loads(archive.read(name).decode("utf-8-sig")), name, routes or {})
            for name in templates
        ]
        return SiteExport("bricks", "template-zip", pages)

    manifest = _json(archive, "manifest.json")
    if manifest.get("schema") != GLOBAL_SCHEMA or manifest.get("version") != 1:
        raise ValueError("Unsupported Bricks Global Export manifest")
    types = manifest.get("types")
    if not isinstance(types, dict):
        raise ValueError("Bricks Global Export has invalid data types")
    dependencies, issues = [], []
    for kind, group in types.items():
        if not isinstance(group, dict):
            raise ValueError(f"Invalid Bricks Global Export data type: {kind}")
        items = group.get("items", [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError(f"Invalid Bricks Global Export items for {kind}")
        if kind != "templates":
            dependencies.append({
                "type": kind, "count": group.get("count", len(items)),
                "files": sorted({item["path"] for item in items if isinstance(item.get("path"), str)}),
                "status": "review", "reason": "Review shared Bricks data on the destination",
            })

    template_items = types.get("templates", {}).get("items", [])
    if not isinstance(template_items, list) or not template_items:
        raise ValueError("Bricks Global Export contains no templates")

    known_ids = {
        kind: {str(item.get("id")) for item in group.get("items", []) if isinstance(item, dict)}
        for kind, group in types.items()
    }
    components = {}
    component_members = {
        item.get("path") for item in types.get("components", {}).get("items", [])
        if isinstance(item.get("path"), str) and item["path"] in names
    }
    for member in sorted(component_members):
        components.update(component_records(_json(archive, member).get("components")))
    pages = []
    for item in template_items:
        member = item.get("path")
        if not isinstance(member, str) or member not in names:
            raise ValueError(f"Missing Bricks template ZIP member: {member}")
        data = _json(archive, member)
        page = _page(data, member, routes or {}, item, components)
        available_components = components.keys() | component_records(data.get("components")).keys()
        for kind, required in (item.get("requires") or {}).items():
            available = available_components if kind == "components" else known_ids.get(kind, set())
            missing = [
                str(ref["id"]) for ref in required
                if isinstance(ref, dict) and ref.get("id") is not None
                and str(ref["id"]) not in available
            ]
            if missing:
                issues.append({"page": page.id, "type": kind, "missing": missing})
        pages.append(page)
    if not routes:
        homes = [page for page in pages if page.kind == "content" and page.route.endswith("-home/")]
        if len(homes) == 1:
            prefix = homes[0].route.removesuffix("home/")
            for page in pages:
                if page.kind not in {"header", "footer"} and page.route.startswith(prefix):
                    suffix = page.route.removeprefix(prefix)
                    page.route = "/" if suffix == "home/" else "/" + suffix
            issues.append({"type": "inferred_routes", "reason": "Routes inferred from exported template names"})
    site = manifest.get("site") or {}
    return SiteExport("bricks", "global-zip", pages, str(site.get("bricksVersion") or ""),
                      dependencies, issues)


def load_bricks_site(path: Path) -> SiteExport:
    if path.is_dir():
        files = sorted(path.rglob("*.json"))
        pages = [
            _page(json.loads(file.read_text(encoding="utf-8-sig")), file.relative_to(path).as_posix(), {})
            for file in files
        ]
        return SiteExport("bricks", "template-directory", pages)
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive:
            return _read_archive(archive)
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        version = str(data.get("bricksVersion") or "") if isinstance(data, dict) else ""
        dependencies = []
        if isinstance(data, dict):
            for kind in ("global_classes", "global_variables", "components"):
                values = data.get(kind)
                if kind == "global_variables":
                    native_variables = data.get("globalVariables")
                    if isinstance(native_variables, (list, dict)) and native_variables:
                        values = native_variables
                if isinstance(values, (list, dict)) and values:
                    dependencies.append({
                        "type": kind, "count": len(values), "files": [path.name],
                        "status": "review", "reason": "Review embedded Bricks data on the destination",
                    })
        return SiteExport("bricks", "template-json", [_page(data, path.name, {})], version, dependencies)
    raise ValueError("Bricks site input must be a template JSON, a directory, or an export ZIP")
