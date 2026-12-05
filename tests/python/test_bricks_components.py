"""Test native Bricks component references and embedded dependencies."""

import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from translation_bridge.parsers.bricks_site import load_bricks_site


def fixture():
    return json.loads((Path(__file__).parents[1] / "fixtures/bricks/site/components-template.json").read_text())


def component_export(tmp_path, mode):
    source = fixture()
    if mode == "json":
        path = tmp_path / "notice.json"
        path.write_text(json.dumps(source))
        return path

    definitions = source["components"]
    component_path = "structure/components/notices.json"
    template_path = "structure/templates/notice.json"
    refs = [{"id": record["id"]} for record in definitions]
    manifest = {
        "schema": "bricks/unified-global-transfer",
        "version": 1,
        "site": {"bricksVersion": "2.4.6"},
        "types": {"templates": {"items": [{
            "path": template_path, "requires": {"components": refs},
        }]}},
    }
    if mode == "archive-library":
        del source["components"]
        manifest["types"]["components"] = {"items": [{**ref, "path": component_path} for ref in refs]}
    path = tmp_path / "notice.bricks.zip"
    with ZipFile(path, "w") as bundle:
        bundle.writestr("manifest.json", json.dumps(manifest))
        bundle.writestr(template_path, json.dumps(source))
        if mode == "archive-library":
            bundle.writestr(component_path, json.dumps({"components": definitions}))
    return path


@pytest.mark.parametrize("target", ["bootstrap", "gutenberg"])
@pytest.mark.parametrize("mode", ["json", "archive-library", "archive-embedded"])
def test_bricks_components_follow_the_definition_root(tmp_path, mode, target):
    source = component_export(tmp_path, mode)
    output = tmp_path / "converted"
    converted = subprocess.run([sys.executable, "-m", "translation_bridge.cli", "transform-site",
                                "bricks", target, str(source), "-o", str(output)],
                               capture_output=True, text=True)
    assert converted.returncode == 0, converted.stderr
    report = json.loads((output / "preflight.json").read_text())
    page = report["pages"][0]
    manifest = json.loads((output / "site-manifest.json").read_text())
    markup = (output / manifest["pages"][0]["output"]).read_text()
    assert markup.count("Shared notice heading") == 2
    assert markup.count("Nested badge heading") == 2
    assert "Detached definition heading" not in markup
    assert "Instance title" not in markup
    assert page["source_counts"]["headings"] == page["generated_counts"]["headings"] == 4
    assert [(entry["element"], entry["type"]) for entry in page["rebuild"]] == [
        ("second", "bricks-component-overrides"),
    ]
    assert all("missing" not in issue for issue in report["issues"])
    if mode == "json":
        assert {entry["type"]: entry["count"] for entry in report["dependencies"]} == {
            "global_variables": 1, "components": 2,
        }


def test_bricks_reports_missing_and_cyclic_references_and_legacy_variables(tmp_path):
    source = fixture()
    source["global_variables"] = source.pop("globalVariables")
    source["content"][1]["cid"] = "unavailable"
    source["components"][1]["elements"][0]["cid"] = "notice"
    path = tmp_path / "notice.json"
    path.write_text(json.dumps(source))
    export = load_bricks_site(path)
    assert {entry["type"]: entry["count"] for entry in export.dependencies}["global_variables"] == 1
    findings = {issue["element"]: issue["reason"] for issue in export.pages[0].rebuild}
    assert "cyclic" in findings["first--badge-instance"]
    assert "Supply" in findings["second"]
