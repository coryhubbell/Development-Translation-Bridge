"""Exercise the Theme Builder portability contract without vendor assets in Git."""

import json
from pathlib import Path
import sys
from zipfile import ZipFile

from translation_bridge.cli import main
from translation_bridge.parsers.divi_theme_builder import load_divi_theme_builder


def _block(name, attrs=None, children=""):
    properties = " " + json.dumps(attrs) if attrs else ""
    return (f"<!-- wp:divi/{name}{properties} -->{children}<!-- /wp:divi/{name} -->" if children
            else f"<!-- wp:divi/{name}{properties} /-->")


def _value(value):
    return {"desktop": {"value": value}}


def _heading(text, **attrs):
    return _block("heading", {**attrs, "title": {"innerContent": _value(text)}})


def _variable(identifier):
    return "$variable(" + json.dumps({"type": "content", "value": {"name": identifier}}) + ")$"


def _assignment(title, layout, *, included=(), excluded=(), default=False):
    return {"title": title, "default": default, "enabled": True, "use_on": list(included), "exclude_from": list(excluded),
            "layouts": {area: {"id": identifier, "enabled": enabled} for area, identifier, enabled in layout}}


def test_divi_theme_packages_preserve_assignments_and_materialize_components(tmp_path, monkeypatch):
    preset = {"title": {"decoration": {"font": {"font": {
        "desktop": {"value": {"headingLevel": "h3", "size": _variable("scale")}},
        "phone": {"value": {"size": "20px"}},
    }}}}}
    header = _heading(_variable("name"), modulePreset=["reference"])
    component = _block("global-layout", {"globalModule": "90"},
                       _block("global-slot", {"slotId": "hero-copy"}, _heading("Instance-only content")))
    body = component + _block("post-content")
    export = {"context": "et_theme_builder", "templates": [
        _assignment("Default", [("header", 10, True)], default=True),
        _assignment("All Posts", [("body", 20, True)], included=["singular:post_type:post:all"]),
        _assignment("Excluded", [("body", 20, True), ("header", 10, False)],
                    included=["search"], excluded=["singular:post_type:page:1"]),
    ], "layouts": {
        "10": {"post_type": "et_header_layout", "data": {"10": header}},
        "20": {"post_type": "et_body_layout", "data": {"20": body}},
    }, "presets": {"module": {"divi/heading": {"items": {"reference": {"attrs": preset}}}}},
        "global_variables": [{"id": "name", "value": "Shared header"}, {"id": "scale", "value": "32px"}],
    }
    library = {"context": "et_builder", "components": {"90": {"post_content":
        _heading("Shared component") + _block("global-slot", {"slotId": "hero-copy"}) +
        _block("global-layout", {"globalModule": "91"})}, "91": {"post_content": _heading("Nested component")}}}
    source = tmp_path / "theme-builder.json"
    components = tmp_path / "components.json"
    source.write_text(json.dumps(export))
    components.write_text(json.dumps(library))

    for target, option in (("gutenberg", "--wordpress-package"), ("bootstrap", "--static-package")):
        output = tmp_path / target
        monkeypatch.setattr(sys, "argv", ["devtb", "transform-site", "divi-5", target, str(source),
                                          option, "--divi-components", str(components), "-o", str(output)])
        assert main() == 0
        report = json.loads((output / "preflight.json").read_text())
        default, posts, excluded = report["template_assignments"]
        assert default["resolved_layouts"] == {"header": "10"}
        assert posts["resolved_layouts"] == {"header": "10", "body": "20"}
        assert posts["wordpress_templates"] == ["single-post"]
        assert "header" not in excluded["resolved_layouts"]
        design = {entry["id"]: entry for entry in report["dependencies"] if entry["type"] == "divi-layout-design"}
        assert design["10"]["presets"] == ["reference"]
        assert design["10"]["variables"] == ["name", "scale"]
        assert design["20"]["components"] == {"90": 1, "91": 1}
        page = (output / "templates/all-posts.html").read_text()
        assert "Shared header" in page and "font-size: 32px" in page and "font-size: 20px" in page
        assert page.index("Shared component") < page.index("Instance-only content") < page.index("Nested component")
        assert any(issue.get("template") == "Excluded" for issue in report["issues"])
        if target == "gutenberg":
            details = report["wordpress_package"]
            with ZipFile(output / details["block_theme"]) as theme:
                block_template = theme.read("translation-bridge-migration/templates/single-post.html").decode()
                assert '<!-- wp:post-content /-->' in block_template and '"slug":"header-10"' in block_template
                assert "Nested component" in block_template
                assert "translation-bridge-migration/templates/search.html" not in theme.namelist()
            assert "Instance-only content" in (output / details["content"]).read_text()
        else:
            assert (output / "redirects.json").is_file()


def test_divi_unavailable_component_keeps_snapshot_and_reports_cycles(tmp_path):
    source = tmp_path / "divi.json"
    self_reference = _block("global-layout", {"globalModule": "90"})
    missing_reference = _block("global-layout", {"globalModule": "99"}, _heading("Inline fallback"))
    source.write_text(json.dumps({
        "context": "et_theme_builder", "templates": [_assignment("Default", [("body", 20, True)], default=True)],
        "layouts": {"20": {"data": {"20": self_reference + missing_reference}}},
        "components": {"90": {"post_content": self_reference}},
    }))
    site = load_divi_theme_builder(source, "bootstrap")
    page, = site.pages
    assert [element.settings["title"] for element in page.document.elements] == ["Default", "Inline fallback"]
    assert {item["id"] for item in page.rebuild if item["type"] == "divi-component"} == {"90", "99"}
