"""End-to-end package regressions using an untouched Elementor exporter ZIP."""

import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pytest

from translation_bridge.cli import main
from translation_bridge.parsers.elementor_kit import load_elementor_kit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "elementor"
KIT = FIXTURES / "mixed-elementor-4.4.2-kit.zip"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"


def test_native_elementor_kit_creates_wordpress_import(tmp_path, monkeypatch):
    output = tmp_path / "wordpress-kit"
    monkeypatch.setattr(sys, "argv", ["devtb", "transform-site", "elementor", "gutenberg", str(KIT),
                                     "--wordpress-package", "-o", str(output)])
    assert main() == 0

    manifest = json.loads((output / "site-manifest.json").read_text())
    assert manifest["source"] == {"framework": "elementor", "format": "website-template", "version": "4.4.2"}
    assert {entry["route"] for entry in manifest["pages"]} == {"/", "/field-guide/"}
    assert {item["type"]: item["count"] for item in manifest["dependencies"]} == {
        "elementor-classes": 1, "elementor-variables": 2, "elementor-default-styles": 1,
    }
    package = manifest["wordpress_package"]
    wxr = ET.parse(output / package["content"]).getroot()
    pages = {item.findtext("title"): item.findtext(CONTENT) for item in wxr.findall("channel/item")}
    assert set(pages) == {"Welcome", "Field Guide"}
    welcome = pages["Welcome"]
    assert welcome.index("Legacy welcome") < welcome.index("Atomic welcome") < welcome.index("Legacy copy inside an Atomic container")
    assert "https://translation-bridge.invalid/field-guide/?from=kit#details" in welcome
    assert "http://127.0.0.1:54947/field-guide/" not in welcome
    assert 'id="details"' in pages["Field Guide"]
    assert 'alt="Elementor kit reference image"' in welcome
    for markup in pages.values():
        assert '"className":"devtb-el-default-h2 devtb-el-class-e-gc-bridge-title"' in markup
        assert 'class="wp-block-heading devtb-el-default-h2 devtb-el-class-e-gc-bridge-title"' in markup
        assert "color: var(--devtb-el-e-gv-bridge-ink)" in markup
        assert "font-family: var(--devtb-el-e-gv-bridge-type)" in markup
        assert "font-weight: 700" in markup and "@media (max-width: 767px)" in markup
    with ZipFile(output / package["block_theme"]) as archive:
        assert "translation-bridge-migration/theme.json" in archive.namelist()


def test_native_elementor_kit_creates_offline_bootstrap(tmp_path, monkeypatch):
    output = tmp_path / "static-kit"
    directory = tmp_path / "source-kit"
    with ZipFile(KIT) as archive:
        archive.extractall(directory)
    site = load_elementor_kit(directory)
    assert site is not None
    image = tmp_path / "media" / "wp-content/uploads/2026/12/bridge-kit-image-2.png"
    image.parent.mkdir(parents=True)
    image.write_bytes((FIXTURES / "mixed-kit-image.png").read_bytes())
    monkeypatch.setattr(sys, "argv", ["devtb", "transform-site", "elementor-4", "bootstrap", str(directory),
                                     "--static-package", "--asset-dir", str(tmp_path / "media"), "-o", str(output)])
    assert main() == 0

    index = (output / "index.html").read_text()
    assert 'href="field-guide.html?from=kit#details"' in index
    assert 'class="devtb-el-default-h2 devtb-el-class-e-gc-bridge-title"' in index
    assert '#146357' in index and '36px' in index and 'font-size: 24px' in index
    assert "127.0.0.1" not in index and "cdn.jsdelivr.net" not in index
    assert (output / "assets/vendor/bootstrap-5.3.9/bootstrap.bundle.min.js").is_file()
    report = json.loads((output / "preflight.json").read_text())
    assert all(not entry["shortfalls"] and not entry["offline"]["unbundled_assets"] for entry in report["pages"])
    homepage = next(entry for entry in report["pages"] if entry["source_counts"]["images"])
    assert homepage["offline"]["verified_anchors"] == 1
    media_path, = homepage["offline"]["media"]
    assert (output / media_path).read_bytes() == image.read_bytes()
    redirects = json.loads((output / "redirects.json").read_text())["redirects"]
    assert any(rule["from"] == "/?page_id=7" and rule["to"] == "/field-guide.html" for rule in redirects)


def test_native_kit_reports_unsafe_and_missing_style_values(tmp_path):
    directory = tmp_path / "kit"
    with ZipFile(KIT) as archive:
        archive.extractall(directory)
    variables_path = directory / "global-variables.json"
    variables = json.loads(variables_path.read_text())
    variables["data"]["e-gv-bridge-ink"]["value"] = "red;}<script>"
    variables_path.write_text(json.dumps(variables))
    site = load_elementor_kit(directory)
    assert {issue["id"] for issue in site.issues} == {"e-gv-bridge-ink"}
    for page in site.pages:
        assert "<script>" not in page.stylesheet
        assert "var(--devtb-el-e-gv-bridge-ink)" not in page.stylesheet
        assert {prop for item in page.rebuild for prop in item.get("properties", [])} == {"color"}

    (directory / "content/page/9.json").unlink()
    with pytest.raises(ValueError, match="Missing or invalid Elementor content member"):
        load_elementor_kit(directory)
