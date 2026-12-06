"""Breakdance page, WordPress preview, and restore package regressions."""

import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest

from translation_bridge.cli import main


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "breakdance"
LAYOUT = FIXTURES / "breakdance-3.0.3-layout.json"
WXR = FIXTURES / "breakdance-3.0.3-wordpress.xml"
MEDIA = FIXTURES / "breakdance-synthetic-map.png"
IMAGE_URL = "http://127.0.0.1:55590/wp-content/uploads/2026/12/breakdance-synthetic-map-1.png"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
PREVIEW = "wordpress-content/11.html"


def convert(monkeypatch, source, target, fixture, output, *options):
    monkeypatch.setattr(sys, "argv", ["devtb", "transform-site", source, target, str(fixture), "-o",
                                     str(output), *options])
    return main()


def change_wxr(tmp_path, *, meta=None, content=None):
    tree = ElementTree.parse(WXR)
    page = tree.find("channel/item")
    if meta is not None:
        for field in page.findall("{*}postmeta"):
            if field.findtext("{*}meta_key") == "_breakdance_data":
                field.find("{*}meta_value").text = meta
    if content is not None:
        page.find(CONTENT).text = content
    path = tmp_path / "changed.xml"
    tree.write(path, encoding="utf-8")
    return path


@pytest.mark.parametrize("target", ["bootstrap", "gutenberg"])
def test_native_breakdance_page_json_matches_wxr(tmp_path, monkeypatch, target):
    layout = tmp_path / "synthetic-breakdance-guide.json"
    layout.write_bytes(LAYOUT.read_bytes())
    rendered = []
    for fixture, format_name in [(layout, "layout-json"), (WXR, "wordpress-wxr")]:
        output = tmp_path / format_name
        assert convert(monkeypatch, "breakdance", target, fixture, output) == 0
        report = json.loads((output / "preflight.json").read_text())
        manifest = json.loads((output / "site-manifest.json").read_text())
        assert report["source"]["framework"] == "breakdance"
        assert report["source"]["format"] == format_name
        page, = manifest["pages"]
        assert page["route"] == "/synthetic-breakdance-guide/"
        markup = (output / page["output"]).read_text()
        assert '<h2>Synthetic Breakdance Field Map</h2>' in markup
        assert '<p>Follow the <strong>marked trail</strong> past the <em>north ridge</em>.</p>' in markup
        assert f'src="{IMAGE_URL}" alt="Synthetic Breakdance trail map" width="320" height="192"' in markup
        assert "padding-top:34px" in markup and "padding-top:14px" in markup
        preflight, = report["pages"]
        assert preflight["source_counts"] == preflight["generated_counts"]
        assert preflight["shortfalls"] == {} and preflight["rebuild"] == []
        assert preflight["media_queries"] == ["(max-width: 767px)"]
        assert report["issues"][0]["type"] == "breakdance-settings"
        rendered.append(markup)
    assert rendered[0] == rendered[1]


def test_saved_metadata_and_exported_element_envelopes(tmp_path, monkeypatch):
    layout = LAYOUT.read_text()
    tree = json.loads(layout)
    enveloped = [
        {"_breakdance_data": json.dumps({"tree_json_string": layout})},
        {"element": tree["root"]["children"][0]},
    ]
    for i, data in enumerate(enveloped):
        fixture = tmp_path / f"breakdance-{i}.json"
        fixture.write_text(json.dumps(data))
        output = tmp_path / str(i)
        assert convert(monkeypatch, "breakdance", "bootstrap", fixture, output) == 0
        assert "<h2>Synthetic Breakdance Field Map</h2>" in (output / f"breakdance-{i}.html").read_text()


@pytest.mark.parametrize("metadata", ["invalid", '{"tree_json_string":"{}"}'])
def test_generic_wxr_warns_instead_of_returning_an_empty_breakdance_draft(tmp_path, monkeypatch, metadata):
    fixture = change_wxr(tmp_path, meta=metadata)
    output = tmp_path / "generic"
    assert convert(monkeypatch, "wordpress", "gutenberg", fixture, output) == 0
    assert "Review the original Breakdance layout" in (output / PREVIEW).read_text()
    report = json.loads((output / "preflight.json").read_text())
    finding, = report["pages"][0]["rebuild"]
    assert finding["type"] == "breakdance-layout"
    assert "could not produce a page preview" in finding["reason"]
    explicit = tmp_path / "breakdance"
    assert convert(monkeypatch, "breakdance", "gutenberg", fixture, explicit) == 1
    assert not explicit.exists()


def test_generic_wxr_preserves_mixed_wordpress_content(tmp_path, monkeypatch):
    content = "<!-- wp:paragraph --><p>Original WordPress introduction.</p><!-- /wp:paragraph -->"
    fixture = change_wxr(tmp_path, content=content)
    output = tmp_path / "mixed"
    assert convert(monkeypatch, "wordpress", "gutenberg", fixture, output) == 0
    assert (output / PREVIEW).read_text() == content
    report = json.loads((output / "preflight.json").read_text())
    assert report["pages"][0]["rebuild"][0]["type"] == "breakdance-layout"


def test_breakdance_reports_unsupported_elements_and_styles(tmp_path, monkeypatch):
    layout = json.loads(LAYOUT.read_text())
    section = layout["root"]["children"][0]
    padding = section["data"]["properties"]["design"]["spacing"]["padding"]
    padding["breakpoint_custom"] = {"top": {"style": "30px"}}
    rich_text = section["children"][1]["data"]["properties"]["content"]["content"]
    rich_text["text"] = '<p style="color:red"><strong>Keep this</strong> [example id="1"]</p>'
    section["children"].append({"id": 42, "data": {"type": "Example\\Query"}, "children": []})
    fixture = tmp_path / "review.json"
    fixture.write_text(json.dumps(layout))
    output = tmp_path / "review"
    assert convert(monkeypatch, "breakdance", "gutenberg", fixture, output) == 0
    markup = (output / "review.html").read_text()
    assert "<strong>Keep this</strong>" in markup and "Review Breakdance element" in markup
    assert "30px" not in markup and "style=\"color:red\"" not in markup and "[example" not in markup
    report = json.loads((output / "preflight.json").read_text())
    findings = report["pages"][0]["rebuild"]
    assert [entry["type"] for entry in findings] == [
        "breakdance-element-settings", "breakdance-element-settings", "breakdance-element",
    ]
    assert "shortcodes" in findings[1]["items"]


@pytest.mark.parametrize("source", ["wordpress", "breakdance"])
def test_wordpress_package_keeps_wxr_and_binds_breakdance_media(tmp_path, monkeypatch, source):
    mirror = tmp_path / "mirror"
    image = mirror / IMAGE_URL.split(":55590/", 1)[1]
    image.parent.mkdir(parents=True)
    image.write_bytes(MEDIA.read_bytes())
    output = tmp_path / "site"
    assert convert(monkeypatch, source, "gutenberg", WXR, output, "--wordpress-package", "--asset-dir",
                   str(mirror)) == 0
    report = json.loads((output / "preflight.json").read_text())
    details = report["wordpress_package"]
    assert details["localized_images"] == 1
    assert (output / details["content"]).read_bytes() == WXR.read_bytes()
    asset_hash = sha256(MEDIA.read_bytes()).hexdigest()
    markup = (output / (PREVIEW if source == "wordpress" else "synthetic-breakdance-guide.html")).read_text()
    assert "<h2>Synthetic Breakdance Field Map</h2>" in markup
    assert 'alt="Synthetic Breakdance trail map"' in markup
    with ZipFile(BytesIO((output / details["import_helper"]).read_bytes())) as helper:
        prefix = "translation-bridge-package-import/"
        record = helper.read(prefix + "manifest.php").split(b"'")[-2]
        settings = json.loads(base64.b64decode(record))
        assert settings["breakdance"] == {"11": {
            "ids": {"14": asset_hash}, "urls": {sha256(IMAGE_URL.encode()).hexdigest(): asset_hash},
        }}
        assert settings["attachments"] == {"14": asset_hash}
        assert prefix + "breakdance.php" in helper.namelist()


@pytest.mark.skipif(not shutil.which("php"), reason="PHP CLI is required to verify the WordPress restore helper")
def test_restore_replaces_attachment_ids_sizes_and_urls_on_retry():
    runtime = FIXTURES.parents[2] / "src/translation_bridge/wordpress_runtime/breakdance.php"
    result = subprocess.run(
        ["php", str(FIXTURES / "restore-media-test.php"), str(runtime), str(LAYOUT)],
        check=True, capture_output=True, text=True,
    )
    assert json.loads(result.stdout) == {"updates": 1, "warning": None, "missing": "Review 1 unresolved Breakdance image references on imported post 7."}
