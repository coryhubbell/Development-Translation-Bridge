"""Native SiteOrigin layout and WordPress transport regressions."""

from pathlib import Path
import json
import sys
from xml.etree import ElementTree

import pytest

from translation_bridge.cli import main


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "siteorigin"
JSON = FIXTURES / "siteorigin-2.39.0-layout.json"
WXR = FIXTURES / "siteorigin-2.39.0-wordpress.xml"


def convert(monkeypatch, source, target, fixture, output, *options):
    monkeypatch.setattr(sys, "argv", ["devtb", "transform-site", source, target, str(fixture), "-o",
                                     str(output), *options])
    return main()


@pytest.mark.parametrize(("fixture", "format_name"), [(JSON, "layout-json"), (WXR, "wordpress-wxr")])
@pytest.mark.parametrize("target", ["bootstrap", "gutenberg"])
def test_native_siteorigin_round_trip(tmp_path, monkeypatch, fixture, format_name, target):
    output = tmp_path / "site"
    assert convert(monkeypatch, "siteorigin", target, fixture, output) == 0
    manifest = json.loads((output / "site-manifest.json").read_text())
    assert manifest["source"]["framework"] == "siteorigin"
    assert manifest["source"]["format"] == format_name
    page, = manifest["pages"]
    assert page["route"] == "/synthetic-siteorigin-guide/"
    markup = (output / page["output"]).read_text()
    assert '<h2>Map survey</h2>' in markup
    assert '<strong>field notes</strong>' in markup
    assert 'href="https://example.test/guide/"' in markup
    assert 'alt="Synthetic SiteOrigin field map"' in markup
    assert 'src="https://fixture.test/wp-content/uploads/2026/12/siteorigin-synthetic-map.png"' in markup
    assert "siteorigin_widget" not in markup
    assert "60%" in markup and "40%" in markup
    assert "padding:42px 20px 12px 20px" in markup and "padding:14px 10px 10px 10px" in markup
    report = json.loads((output / "preflight.json").read_text())
    assert report["pages"][0]["shortfalls"] == {}
    assert any(issue["type"] == "siteorigin-breakpoints" for issue in report["issues"])


def test_wordpress_wxr_renders_siteorigin_without_rewriting_the_original_package(tmp_path, monkeypatch):
    output = tmp_path / "site"
    assert convert(monkeypatch, "wordpress", "gutenberg", WXR, output, "--wordpress-package") == 0
    manifest = json.loads((output / "site-manifest.json").read_text())
    page, = manifest["pages"]
    assert page["output"] == "wordpress-content/4.html"
    markup = (output / page["output"]).read_text()
    assert '<h2>Map survey</h2>' in markup and 'alt="Synthetic SiteOrigin field map"' in markup
    assert "siteorigin_widget" not in markup
    assert (output / manifest["wordpress_package"]["content"]).read_bytes() == WXR.read_bytes()


def test_unknown_widgets_and_active_html_are_reported(tmp_path, monkeypatch):
    layout = json.loads(JSON.read_text())
    layout["widgets"][0]["panels_info"]["class"] = "Example_Query_Widget"
    layout["widgets"][1]["content"] = (
        '<p onmouseover="example()">Visible [custom_shortcode]</p><script>example()</script>'
        '<img src="https://fixture.test/cat.png" alt="Cat"><a href="javascript:example()">Unsafe link</a>'
    )
    fixture = tmp_path / "manual.json"
    fixture.write_text(json.dumps(layout))
    output = tmp_path / "site"
    assert convert(monkeypatch, "siteorigin", "gutenberg", fixture, output) == 0
    report = json.loads((output / "preflight.json").read_text())
    findings = report["pages"][0]["rebuild"]
    assert [finding["type"] for finding in findings] == ["siteorigin-widget", "siteorigin-widget-markup", "siteorigin-style"]
    markup = (output / "synthetic-siteorigin-guide.html").read_text()
    assert "Example_Query_Widget" in markup and "Visible" in markup and 'alt="Cat"' in markup
    assert "<script" not in markup and "onmouseover" not in markup and "javascript:" not in markup
    assert "[custom_shortcode]" not in markup


def test_siteorigin_uses_a_supplied_mobile_breakpoint(tmp_path, monkeypatch):
    output = tmp_path / "site"
    assert convert(monkeypatch, "siteorigin", "bootstrap", JSON, output,
                   "--siteorigin-mobile-width", "640") == 0
    markup = (output / "synthetic-siteorigin-guide.html").read_text()
    assert "@media (max-width: 640px)" in markup and "780px" not in markup
    preflight = json.loads((output / "preflight.json").read_text())
    assert preflight["issues"][0]["mobile_width"] == 640


def test_wordpress_wxr_reports_a_layout_that_cannot_be_rendered(tmp_path, monkeypatch):
    fixture = tmp_path / "layout.xml"
    fixture.write_text(WXR.read_text().replace(">panels_data<", ">missing_panels_data<"))
    output = tmp_path / "site"
    assert convert(monkeypatch, "wordpress", "gutenberg", fixture, output) == 0
    report = json.loads((output / "preflight.json").read_text())
    assert report["pages"][0]["rebuild"][0]["type"] == "siteorigin-layout"
    assert "[siteorigin_widget " in (output / "wordpress-content/4.html").read_text()


def test_native_wordpress_image_widget_reads_wxr_attachment(tmp_path, monkeypatch):
    tree = ElementTree.parse(WXR)
    page = tree.find("channel/item")
    meta = next(meta for meta in page.findall("{*}postmeta") if meta.findtext("{*}meta_key") == "panels_data")
    layout = (
        'a:3:{s:7:"widgets";a:1:{i:0;a:2:{s:13:"attachment_id";i:5;'
        's:11:"panels_info";a:3:{s:5:"class";s:21:"WP_Widget_Media_Image";s:4:"grid";i:0;s:4:"cell";i:0;}}}'
        's:5:"grids";a:1:{i:0;a:1:{s:5:"cells";i:1;}}'
        's:10:"grid_cells";a:1:{i:0;a:2:{s:4:"grid";i:0;s:6:"weight";d:1;}}}'
    )
    meta.find("{*}meta_value").text = layout
    file = tmp_path / "image.xml"
    tree.write(file, encoding="utf-8")
    output = tmp_path / "site"
    assert convert(monkeypatch, "siteorigin", "bootstrap", file, output) == 0
    markup = (output / "synthetic-siteorigin-guide.html").read_text()
    assert 'src="https://fixture.test/wp-content/uploads/2026/12/siteorigin-synthetic-map.png"' in markup
    assert 'alt="Synthetic SiteOrigin field map"' in markup


def test_wordpress_wxr_retains_mixed_content_for_review(tmp_path, monkeypatch):
    tree = ElementTree.parse(WXR)
    page = tree.find("channel/item")
    content = page.find("{http://purl.org/rss/1.0/modules/content/}encoded")
    content.text = "<!-- wp:paragraph --><p>Keep the original introduction.</p><!-- /wp:paragraph -->" + content.text
    file = tmp_path / "mixed.xml"
    tree.write(file, encoding="utf-8")
    output = tmp_path / "site"
    assert convert(monkeypatch, "wordpress", "gutenberg", file, output) == 0
    assert (output / "wordpress-content/4.html").read_text() == content.text
    report = json.loads((output / "preflight.json").read_text())
    assert report["pages"][0]["rebuild"][0]["type"] == "siteorigin-layout"
