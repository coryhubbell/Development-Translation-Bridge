"""Regression coverage for the WordPress import package produced by transform-site."""

import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from translation_bridge.converters.gutenberg import GutenbergConverter
from translation_bridge.parsers.wordpress_export import ENCODED_CONTENT, read_wxr
from translation_bridge.site_migration import SiteExport, SitePage, convert_site
from translation_bridge.parsers.universal import UniversalDocument, UniversalElement


REPO = Path(__file__).resolve().parents[2]
WXR = REPO / "tests/fixtures/wpbakery/responsive-wxr.xml"


def run_site(source, target, input_path, output, *args):
    return subprocess.run(
        [sys.executable, "-m", "translation_bridge.cli", "transform-site", source, target,
         str(input_path), "-o", str(output), *args],
        env={**os.environ, "PYTHONPATH": str(REPO / "src")}, capture_output=True, text=True,
    )


def theme_zip(path, prefix=""):
    with ZipFile(path, "w") as zip_file:
        zip_file.writestr(prefix + "style.css", "/*\nTheme Name: Original block theme\n*/")
        zip_file.writestr(prefix + "templates/index.html", "<!-- wp:post-content /-->")
        zip_file.writestr(prefix + "parts/header.html", '<!-- wp:navigation {"ref":54} /-->')
        zip_file.writestr(prefix + "theme.json", '{"version":2}')


def test_builder_to_wordpress_package(tmp_path):
    output = tmp_path / "out"
    result = run_site("wpbakery", "gutenberg", WXR, output, "--wordpress-package")
    assert result.returncode == 0, result.stderr + result.stdout
    manifest = json.loads((output / "site-manifest.json").read_text())
    assert [page["wordpress_path"] for page in manifest["pages"]] == ["/home/", "/details/"]
    package = manifest["wordpress_package"]
    assert package["content_mode"] == package["theme_mode"] == "generated"
    items = read_wxr(output / package["content"], "generated WXR")
    assert [item.findtext("{*}post_name") for item in items] == ["home", "details"]
    assert [item.findtext("{*}status") for item in items] == ["draft", "draft"]
    assert '<a href="https://translation-bridge.invalid/details/">' in items[0].findtext(ENCODED_CONTENT)
    assert "Details for site readers" in items[1].findtext(ENCODED_CONTENT)
    with ZipFile(output / package["block_theme"]) as zip_file:
        settings = json.loads(zip_file.read("translation-bridge-migration/theme.json"))
        assert {part["name"] for part in settings["templateParts"]} == {"header", "footer"}
        assert b"wp:page-list" in zip_file.read("translation-bridge-migration/parts/header.html")
        assert b"wp:post-content" in zip_file.read("translation-bridge-migration/templates/page.html")
    repeated = run_site("wpbakery", "gutenberg", WXR, output, "--wordpress-package")
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout


def test_preserves_native_source_exports(tmp_path):
    input_xml = tmp_path / "native.xml"
    input_xml.write_text(WXR.read_text().replace(
        'Responsive WPBakery migration</strong> &amp; layout',
        'Native &amp; styled heading</strong>',
    ))
    original = tmp_path / "site-editor.zip"
    theme_zip(original)
    output = tmp_path / "native"
    result = run_site("gutenberg", "gutenberg", input_xml, output, "--wordpress-package", "--block-theme", str(original))
    assert result.returncode == 0, result.stderr + result.stdout
    manifest = json.loads((output / "site-manifest.json").read_text())
    package = manifest["wordpress_package"]
    assert package["content_mode"] == package["theme_mode"] == "native"
    assert (output / package["content"]).read_bytes() == input_xml.read_bytes()
    assert package["theme_wrapped"] is True
    with ZipFile(original) as original_archive, ZipFile(output / package["block_theme"]) as installed_archive:
        assert original_archive.namelist()
        assert all(
            original_archive.read(name) == installed_archive.read(f"site-editor/{name}")
            for name in original_archive.namelist()
        )
    assert (output / manifest["pages"][0]["output"]).read_text() == read_wxr(input_xml, "fixture")[0].findtext(ENCODED_CONTENT)
    report = json.loads((output / "preflight.json").read_text())
    assert any(issue.get("ids") == [54] for issue in report["issues"])


def test_wordpress_theme_validation_and_dry_run(tmp_path):
    original = tmp_path / "theme.zip"
    theme_zip(original, "my-theme/")
    output = tmp_path / "preview"
    preview = run_site("wpbakery", "gutenberg", WXR, output, "--wordpress-package", "--block-theme", str(original), "--dry-run")
    assert preview.returncode == 0, preview.stderr + preview.stdout
    assert not output.exists() and '"theme_mode": "native"' in preview.stdout

    with ZipFile(original, "a") as zip_file:
        zip_file.writestr("../unsafe.html", "bad archive member")
    rejected = run_site("wpbakery", "gutenberg", WXR, output, "--wordpress-package", "--block-theme", str(original))
    assert rejected.returncode == 1
    assert "ZIP member" in rejected.stderr + rejected.stdout
    assert not output.exists()


def test_wordpress_import_helper_bundles_local_images_and_scopes_navigation(tmp_path):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9GkAAAAASUVORK5CYII="
    )
    source = tmp_path / "native.xml"
    markup = (
        '<!-- wp:image --><figure class="wp-block-image"><img src="/wp-content/uploads/hero.png" alt="Hero">'
        '<img src="/wp-content/uploads/linked.png"><img src="/wp-content/uploads/invalid.png">'
        '<img src="/wp-content/uploads/escape.png"></figure><!-- /wp:image -->'
        '<!-- wp:navigation-link {"kind":"post-type","type":"page","id":31,"url":"/details/"} /-->'
    )
    source.write_text(re.sub(r"<content:encoded><!\[CDATA\[.*?\]\]></content:encoded>",
                             lambda _: f"<content:encoded><![CDATA[{markup}]]></content:encoded>",
                             WXR.read_text(), count=1, flags=re.S))
    media = tmp_path / "mirror" / "wp-content" / "uploads"
    media.mkdir(parents=True)
    (media / "hero.png").write_bytes(png)
    (media / "linked.png").write_bytes(png)
    (media / "invalid.png").write_bytes(b"<svg></svg>")
    outside = tmp_path / "outside.png"
    outside.write_bytes(png)
    (media / "escape.png").symlink_to(outside)
    theme = tmp_path / "native-theme.zip"
    theme_zip(theme)
    output = tmp_path / "native"
    result = run_site("gutenberg", "gutenberg", source, output, "--wordpress-package",
                      "--block-theme", str(theme), "--asset-dir", str(tmp_path / "mirror"))
    assert result.returncode == 0, result.stderr + result.stdout
    report = json.loads((output / "preflight.json").read_text())
    package = report["wordpress_package"]
    assert package["localized_images"] == 1
    assert package["navigation_remapping"] is True
    assert (output / package["content"]).read_bytes() == source.read_bytes()
    assert "Tools → Translation Bridge Import" in (output / package["instructions"]).read_text()
    missing = next(issue for issue in report["issues"] if issue["type"] == "wordpress-unbundled-media")
    assert missing["urls"] == ["/wp-content/uploads/escape.png", "/wp-content/uploads/invalid.png"]
    key = sha256(png).hexdigest()
    with ZipFile(output / package["import_helper"]) as archive:
        root = "translation-bridge-package-import/"

        def payload(name):
            php = archive.read(root + name)
            assert b"defined('ABSPATH')" in php
            return base64.b64decode(php.split(b"return '", 1)[1].split(b"'", 1)[0])

        assert payload(f"media/{key}.php") == png
        manifest = json.loads(payload("manifest.php"))
        assert manifest["wxr"] == sha256(source.read_bytes()).hexdigest()
        assert manifest["theme"] == "native-theme"
        assert list(manifest["media"]) == [key]
        assert manifest["media"][key]["alt"] == "Hero"
        assert manifest["posts"]["30"][sha256(b"/wp-content/uploads/hero.png").hexdigest()] == key
        assert manifest["templates"]["parts/header.html"]["media"] == {}


def test_migrated_header_and_footer_become_template_parts(tmp_path):
    document = UniversalDocument(elements=[
        UniversalElement("copy", widget_type="text-editor", settings={"editor": "Imported builder copy"}),
    ])
    pages = [
        SitePage(str(index), title, kind, "source", route, document)
        for index, (kind, title, route) in enumerate((
            ("content", "Page", "/"), ("header", "Header", "/templates/header/"),
            ("footer", "Footer", "/templates/footer/"),
        ))
    ]
    output = tmp_path / "site"
    result = convert_site(SiteExport("builder", "native", pages), "gutenberg", GutenbergConverter(), output, wordpress_package=True)
    theme = output / result["wordpress_package"]["block_theme"]
    with ZipFile(theme) as zip_file:
        assert b"Imported builder copy" in zip_file.read("translation-bridge-migration/parts/header.html")
        assert b"Imported builder copy" in zip_file.read("translation-bridge-migration/parts/footer.html")
