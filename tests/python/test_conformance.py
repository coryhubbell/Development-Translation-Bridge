"""RFC 5.0 Phase 1 — dual-engine conformance suite.

Shared real fixtures are parsed by BOTH engines; the outputs must
(a) validate against the canonical universal-element schema
(schema/universal-element.schema.json — asserted structurally here to keep
the suite dependency-free), and (b) agree on extracted content.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tests"))

from smoke_lib import php_prologue, run_php_harness, strip_php_banner  # noqa: E402


# ---------------------------------------------------------------------------
# Schema shape assertions (mirrors schema/universal-element.schema.json)
# ---------------------------------------------------------------------------

_EL_TYPES = {"section", "container", "column", "widget"}
_BREAKPOINTS = {"desktop", "tablet", "phone"}
_STATES = {"default", "hover"}


def assert_universal_element(element, path="root"):
    assert isinstance(element, dict), f"{path}: element is not an object"
    assert element.get("elType") in _EL_TYPES, f"{path}: bad elType {element.get('elType')!r}"
    if element["elType"] == "widget":
        assert isinstance(element.get("widgetType"), str) and element["widgetType"], (
            f"{path}: widget without widgetType"
        )
    assert isinstance(element.get("settings"), dict), f"{path}: settings must be an object"
    assert isinstance(element.get("elements"), list), f"{path}: elements must be a list"

    responsive = element.get("responsive")
    if responsive is not None:
        assert isinstance(responsive, dict), f"{path}: responsive must be an object"
        assert set(responsive.keys()) <= {"styles", "fields"}, f"{path}: bad responsive keys"
        maps = []
        if isinstance(responsive.get("styles"), dict):
            maps.append(responsive["styles"])
        if isinstance(responsive.get("fields"), dict):
            maps.extend(v for v in responsive["fields"].values() if isinstance(v, dict))
        for bp_map in maps:
            assert set(bp_map.keys()) <= _BREAKPOINTS, f"{path}: bad breakpoint keys {bp_map.keys()}"
            for states in bp_map.values():
                assert set(states.keys()) <= _STATES, f"{path}: bad state keys {states.keys()}"

    for i, child in enumerate(element["elements"]):
        assert_universal_element(child, f"{path}/elements[{i}]")


def collect_text(element, out):
    for value in element.get("settings", {}).values():
        if isinstance(value, str) and value.strip():
            out.append(value.strip())
        elif isinstance(value, dict):
            for sub in value.values():
                if isinstance(sub, str) and sub.strip():
                    out.append(sub.strip())
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    for sub in item.values():
                        if isinstance(sub, str) and sub.strip():
                            out.append(sub.strip())
    for child in element.get("elements", []):
        collect_text(child, out)


# ---------------------------------------------------------------------------
# PHP-side universal export
# ---------------------------------------------------------------------------

PHP_UNIVERSAL_HARNESS = r"""
use DEVTB\TranslationBridge\Parsers\{parser_class};

$content = file_get_contents('{fixture}');
$parser = new {parser_class}();
$components = $parser->parse($content);
echo json_encode(array_map(fn($c) => $c->to_universal(), $components));
"""


def php_universal(parser_class: str, fixture: Path) -> list:
    source = php_prologue() + PHP_UNIVERSAL_HARNESS.format(
        parser_class=parser_class, fixture=str(fixture)
    )
    output = strip_php_banner(run_php_harness(source, "_conformance_harness.php"))
    return json.loads(output)


# ---------------------------------------------------------------------------
# Conformance cases: (fixture, PHP parser class, python parser factory, sanity strings)
# ---------------------------------------------------------------------------


def _python_elementor(path):
    from translation_bridge.parsers.elementor import ElementorParser

    return ElementorParser().parse(json.loads(path.read_text())).to_dict()["elements"]


def _python_divi(path):
    from translation_bridge.parsers.divi import DiviParser

    return DiviParser().parse(path.read_text()).to_dict()["elements"]


def _python_oxygen6(path):
    from translation_bridge.parsers.oxygen6 import Oxygen6Parser

    return Oxygen6Parser().parse(json.loads(path.read_text())).to_dict()["elements"]


CASES = [
    pytest.param(
        "tests/fixtures/elementor/kitchen-sink.json",
        "DEVTB_Elementor_Parser",
        _python_elementor,
        ["Kitchen Sink Hero", "Get started", "We cut migration time"],
        id="elementor-kitchen-sink",
    ),
    pytest.param(
        "tests/fixtures/divi/kitchen-sink.txt",
        "DEVTB_DIVI_Parser",
        _python_divi,
        ["DIVI Kitchen Sink", "Start migration", "Maya Chen"],
        id="divi-kitchen-sink",
    ),
    pytest.param(
        "tests/fixtures/oxygen6/breakdance-element-export.json",
        "DEVTB_Oxygen6_Parser",
        _python_oxygen6,
        ["Genre:"],
        id="breakdance-real-export",
    ),
]


@pytest.mark.parametrize("fixture,php_parser,python_parse,sanity", CASES)
class TestDualEngineConformance:
    def test_php_engine_emits_schema_valid_universal(self, fixture, php_parser, python_parse, sanity):
        elements = php_universal(php_parser, REPO_ROOT / fixture)
        assert elements, "PHP engine produced no elements"
        for i, element in enumerate(elements):
            assert_universal_element(element, f"php[{i}]")

    def test_python_engine_emits_schema_valid_universal(self, fixture, php_parser, python_parse, sanity):
        elements = python_parse(REPO_ROOT / fixture)
        assert elements, "Python engine produced no elements"
        for i, element in enumerate(elements):
            assert_universal_element(element, f"py[{i}]")

    def test_engines_agree_on_content(self, fixture, php_parser, python_parse, sanity):
        php_text: list = []
        for element in php_universal(php_parser, REPO_ROOT / fixture):
            collect_text(element, php_text)
        py_text: list = []
        for element in python_parse(REPO_ROOT / fixture):
            collect_text(element, py_text)

        php_blob = "\n".join(php_text)
        py_blob = "\n".join(py_text)
        for needle in sanity:
            assert needle in php_blob, f"PHP engine lost content: {needle}"
            assert needle in py_blob, f"Python engine lost content: {needle}"


# ---------------------------------------------------------------------------
# Phase 2 — cross-engine interchange
# ---------------------------------------------------------------------------

PHP_TRANSLATE_UNIVERSAL_HARNESS = r"""
use DEVTB\TranslationBridge\Core\DEVTB_Translator;

$document = json_decode(file_get_contents('{doc_path}'), true);
$translator = new DEVTB_Translator();
echo $translator->translate_universal($document, '{target}');
"""


class TestCrossEngineInterchange:
    """A document parsed by one engine converts correctly in the other."""

    def test_python_parsed_document_converts_in_php(self, tmp_path):
        from translation_bridge.parsers.elementor import ElementorParser

        fixture = REPO_ROOT / "tests/fixtures/elementor/kitchen-sink.json"
        document = ElementorParser().parse(json.loads(fixture.read_text())).to_dict()

        doc_path = tmp_path / "universal-doc.json"
        doc_path.write_text(json.dumps(document))

        source = php_prologue() + PHP_TRANSLATE_UNIVERSAL_HARNESS.format(
            doc_path=str(doc_path), target="gutenberg"
        )
        output = strip_php_banner(run_php_harness(source, "_cross_engine_harness.php"))

        for needle in ("Kitchen Sink Hero", "Get started", "We cut migration time"):
            assert needle in output, f"content lost crossing engines: {needle}"
        assert "<!-- wp:" in output

    def test_php_parsed_document_converts_in_python(self):
        from translation_bridge.converters.gutenberg import GutenbergConverter

        elements = php_universal(
            "DEVTB_DIVI_Parser", REPO_ROOT / "tests/fixtures/divi/kitchen-sink.txt"
        )
        output = GutenbergConverter().convert({"elements": elements})

        for needle in ("DIVI Kitchen Sink", "Start migration", "Maya Chen"):
            assert needle in output, f"content lost crossing engines: {needle}"


# ---------------------------------------------------------------------------
# Phase 2 tail — component→universal translation is engine-identical
# ---------------------------------------------------------------------------

PHP_MIRROR_HARNESS = r"""
use DEVTB\TranslationBridge\Parsers\{parser_class};

$content = file_get_contents('{fixture}');
$components = (new {parser_class}())->parse($content);
echo json_encode([
    'components' => array_map(fn($c) => $c->to_array(), $components),
    'universal'  => array_map(fn($c) => $c->to_universal(), $components),
]);
"""


@pytest.mark.parametrize("fixture,php_parser,python_parse,sanity", CASES)
class TestComponentInterchangeMirror:
    """translation_bridge.interchange must translate the legacy component
    shape EXACTLY like DEVTB_Component::to_universal() — one vocabulary,
    two conforming implementations."""

    def test_python_mirror_matches_php_to_universal(self, fixture, php_parser, python_parse, sanity):
        from translation_bridge.interchange import component_to_element

        source = php_prologue() + PHP_MIRROR_HARNESS.format(
            parser_class=php_parser, fixture=str(REPO_ROOT / fixture)
        )
        payload = json.loads(strip_php_banner(run_php_harness(source, "_mirror_harness.php")))

        assert payload["components"], "PHP engine produced no components"
        for i, (component, expected) in enumerate(
            zip(payload["components"], payload["universal"])
        ):
            assert component_to_element(component) == expected, (
                f"engines disagree on component[{i}] ({component.get('type')!r})"
            )


@pytest.mark.parametrize("source", ["elementor", "elementor-4"])
@pytest.mark.parametrize("target", ["gutenberg", "bootstrap"])
@pytest.mark.parametrize("fixture_name", ["mixed-legacy-atomic", "mixed-elementor-4.4.2-export"])
def test_mixed_elementor_keeps_all_headings_in_both_runtimes(
    source, target, fixture_name, tmp_path
):
    from translation_bridge.parsers.gutenberg import GutenbergParser

    # Independent expectations catch source-side loss even if the fidelity
    # score counts only what made it through the parser.
    fixture = REPO_ROOT / "tests/fixtures/elementor" / f"{fixture_name}.json"
    expected = [
        "Legacy top-level heading",
        "Atomic heading in a legacy container",
        "Legacy sibling in a legacy container",
        "Legacy heading in an Atomic container",
        "Atomic sibling in an Atomic container",
    ]
    output_file = tmp_path / f"{target}.html"
    python_run = subprocess.run(
        [
            sys.executable, "-m", "translation_bridge.cli", "transform",
            source, target, str(fixture), "-o", str(output_file),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "5/5 content strings preserved" in python_run.stdout

    php_source = php_prologue() + rf"""
use DEVTB\TranslationBridge\Core\DEVTB_Translator;
$translator = new DEVTB_Translator();
echo $translator->translate(file_get_contents('{fixture}'), '{source}', '{target}');
"""
    php_output = strip_php_banner(
        run_php_harness(php_source, f"_{fixture_name}_{source}_{target}_harness.php")
    )
    for output in (output_file.read_text(), php_output):
        assert re.findall(r"<h2[^>]*>([^<]*)</h2>", output) == expected
        if target == "gutenberg":
            assert output.count("<!-- wp:heading") == len(expected)
            document = GutenbergParser().parse(output)
            assert [len(root.elements) for root in document.elements] == [0, 2, 2]


@pytest.mark.parametrize("target", ["gutenberg", "bootstrap"])
@pytest.mark.parametrize(
    "source, filename, expected",
    [
        ("divi", "portability-page.json", [
            "<h2>Divi Four Heading</h2>", "Divi Four paragraph",
            'href="/original-link/"', 'src="https://example.test/divi-four.png"',
            'alt="Divi Four image"', "Divi Four email", "Send Divi Four note",
        ]),
        ("divi-5", "portability-library.json", [
            "Divi Five Heading</h3>", "Content after the nested group.",
            "Resolved Divi button", 'href="/original-link/"',
            'src="https://example.test/divi-five.png"', 'alt="Divi Five image"',
            "Divi Five email", "Send Divi Five note", "Second library layout.",
            "Divi Five feature", "Divi Five description",
        ]),
    ],
)
def test_divi_portability_converts_native_content(source, filename, expected, target, tmp_path):
    from smoke_lib import find_unbalanced_delimiters

    fixture = REPO_ROOT / "tests/fixtures/divi" / filename
    output_file = tmp_path / f"{target}.html"
    subprocess.run(
        [sys.executable, "-m", "translation_bridge.cli", "transform",
         source, target, str(fixture), "-o", str(output_file)],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    )
    php_source = php_prologue() + rf"""
$translator = new DEVTB\TranslationBridge\Core\DEVTB_Translator();
echo $translator->translate(file_get_contents('{fixture}'), '{source}', '{target}');
"""
    php_output = strip_php_banner(
        run_php_harness(php_source, f"_{source}_{target}_portability_harness.php")
    )
    for output in (output_file.read_text(), php_output):
        assert "[et_pb_" not in output
        assert "$variable(" not in output
        assert "<form" not in output
        assert "Divi contact form requires manual setup." in output
        assert all(output.count(value) == 1 for value in expected)
        if source == "divi-5":
            assert "https://www.youtube.com/watch?v=UTl3rHGhFeA" in output
        if target == "gutenberg":
            assert "<!-- wp:" in output
            assert not find_unbalanced_delimiters(output)
            if source == "divi-5":
                assert 'is-provider-youtube wp-block-embed-youtube"' in output
        else:
            assert not re.search(r"<p[^>]*>\s*<(?:p|h[1-6])\b", output)


def test_divi_portability_rejects_invalid_export():
    from translation_bridge.parsers.divi import DiviParser

    with pytest.raises(ValueError, match="page or library layout"):
        DiviParser().parse('{"context":"et_theme_builder","data":{}}')
    with pytest.raises(ValueError, match="no layouts"):
        DiviParser().parse('{"context":"et_builder","data":[]}')


@pytest.mark.parametrize("target", ["gutenberg", "bootstrap"])
def test_native_kadence_php_preserves_nested_buttons_once(target):
    fixture = REPO_ROOT / "tests/fixtures/kadence/native-3.9.2.html"
    php_source = php_prologue() + rf"""
$translator = new DEVTB\TranslationBridge\Core\DEVTB_Translator();
echo $translator->translate(file_get_contents('{fixture}'), 'kadence', '{target}');
"""
    output = strip_php_banner(run_php_harness(php_source, f"_kadence_{target}_harness.php"))
    assert output.count("Native Kadence migration heading") == 1
    assert output.count("Read the field guide") == 1
    assert output.count("See the details") == 1
    assert re.search(r'<a\b[^>]*href="/field-guide/"', output)
    assert re.search(r'<a\b[^>]*href="/details/"', output)
