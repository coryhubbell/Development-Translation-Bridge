import json
from pathlib import Path
import sys
from unittest.mock import patch
from xml.sax.saxutils import escape

import pytest

from translation_bridge.cli import main


FIXTURES = Path(__file__).parents[1] / "fixtures/oxygen6"
PAGE = FIXTURES / "native-settings-page.json"
SETTINGS = FIXTURES / "native-settings.json"


def convert(path, out, settings=None, target="bootstrap"):
    args = ["transform-site", "oxygen-6", target, str(path), "--output-dir", str(out)]
    if settings:
        args.extend(["--oxygen-settings", str(settings)])
    with patch.object(sys, "argv", ["devtb", *args]):
        return main()


@pytest.mark.parametrize("transport", ["json", "wxr"])
@pytest.mark.parametrize("target", ["bootstrap", "gutenberg"])
def test_native_settings_companion_preserves_styles_and_paragraph(tmp_path, transport, target):
    source = PAGE
    if transport == "wxr":
        source = tmp_path / "page.xml"
        meta = escape(PAGE.read_text())
        source.write_text(
            '<rss xmlns:wp="http://wordpress.org/export/1.2/"><channel><wp:wxr_version>1.2</wp:wxr_version>'
            '<item><title>Native settings page</title><wp:post_name>native-settings-page</wp:post_name>'
            '<wp:post_type>page</wp:post_type><wp:post_id>1</wp:post_id>'
            f'<wp:postmeta><wp:meta_key>_oxygen_data</wp:meta_key><wp:meta_value>{meta}</wp:meta_value>'
            '</wp:postmeta></item></channel></rss>'
        )
    out = tmp_path / "result"
    assert convert(source, out, SETTINGS, target) == 0
    markup = (out / "native-settings-page.html").read_text()
    assert "<p>Use the <strong>field map</strong>.</p>" in markup
    assert ':root{--field-accent:#1d624f}' in markup
    assert '.oxygen-native-card{padding-top:52px;color:var(--field-accent)}' in markup
    assert '@media (max-width: 479px){.oxygen-native-card{padding-top:16px}}' in markup
    assert markup.count('oxygen-native-card"') >= 2
    preflight = json.loads((out / "preflight.json").read_text())["pages"][0]
    assert preflight["rebuild"] == []
    assert preflight["media_queries"] == ["(max-width: 479px)"]


def test_without_companion_rebuild_is_preserved_and_paragraph_is_fixed(tmp_path):
    out = tmp_path / "result"
    assert convert(PAGE, out) == 0
    markup = (out / "native-settings-page.html").read_text()
    assert "<p>Use the <strong>field map</strong>.</p>" in markup
    assert "oxygen-native-card" not in markup
    rebuild = json.loads((out / "preflight.json").read_text())["pages"][0]["rebuild"]
    assert [(item["type"], item["ids"]) for item in rebuild] == [
        ("selectors", ["field-card"]), ("selectors", ["field-card"]),
    ]


def test_custom_breakpoints_and_nonportable_settings_are_reported(tmp_path):
    data = json.loads(SETTINGS.read_text())
    selector, = json.loads(data["oxy_selectors_json_string"])
    selector["properties"]["fixture-compact"] = {"spacing": {"spacing": {"padding": {"right": {"style": "1.5rem"}}}}}
    selector["properties"]["unknown-breakpoint"] = {"typography": {"color": "{var-missing}"}}
    selector["properties"]["breakpoint_base"]["spacing"]["spacing"]["padding"]["left"] = {"style": "1px; color:red"}
    unused = {"type": "class", "id": "unreferenced", "name": "other-page",
              "properties": {"breakpoint_base": {"typography": {"color": "red"}}}}
    data["oxy_selectors_json_string"] = json.dumps([selector, unused])
    data["preferences"] = json.dumps({"customBreakpoints": [{"id": "fixture-compact", "minWidth": 500, "maxWidth": 620}]})
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(data))
    out = tmp_path / "result"
    assert convert(PAGE, out, settings) == 0
    markup = (out / "native-settings-page.html").read_text()
    assert "@media (min-width: 500px) and (max-width: 620px){.oxygen-native-card{padding-right:1.5rem}}" in markup
    assert "color:red" not in markup and ".other-page" not in markup
    rebuild = json.loads((out / "preflight.json").read_text())["pages"][0]["rebuild"]
    assert [item["type"] for item in rebuild] == ["selector-styles"]


def test_wrong_settings_file_is_rejected_without_creating_output(tmp_path, capsys):
    out = tmp_path / "result"
    assert convert(PAGE, out, PAGE) == 1
    assert "Expected an Oxygen 6 site settings export" in capsys.readouterr().err
    assert not out.exists()


def test_responsive_variables_resolve_and_cycles_stay_in_review(tmp_path):
    data = json.loads(SETTINGS.read_text())
    selector, = json.loads(data["oxy_selectors_json_string"])
    selector["properties"]["breakpoint_base"]["spacing"]["spacing"]["padding"]["top"] = "{var-gap}"
    selector["properties"]["breakpoint_base"]["spacing"]["spacing"]["padding"]["left"] = "{var-cycle}"
    data["oxy_selectors_json_string"] = json.dumps([selector])
    variables = json.loads(data["variables_json_string"])
    variables.extend([
        {"id": "gap", "cssVariableName": "field-gap", "type": "unit", "value": {
            "breakpoint_base": {"number": 52, "unit": "px"},
            "breakpoint_phone_portrait": {"style": "16px"},
        }},
        {"id": "cycle", "cssVariableName": "field-cycle", "type": "unit", "value": "{var-cycle}"},
    ])
    data["variables_json_string"] = json.dumps(variables)
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(data))
    out = tmp_path / "result"
    assert convert(PAGE, out, settings) == 0
    markup = (out / "native-settings-page.html").read_text()
    assert "padding-top:var(--field-gap)" in markup
    assert "--field-gap:52px" in markup
    assert "@media (max-width: 479px){:root{--field-gap:16px}" in markup
    assert "--field-cycle" not in markup
    assert json.loads((out / "preflight.json").read_text())["pages"][0]["rebuild"][0]["type"] == "selector-styles"
