"""Regression tests for offline Bootstrap assets and migration routes."""

import json
from pathlib import Path

from translation_bridge.converters.bootstrap import BootstrapConverter
from translation_bridge.parsers.universal import UniversalDocument, UniversalElement
from translation_bridge.site_migration import SiteExport, SitePage, convert_site


def page(id_, route, source_url, markup, aliases=()):
    return SitePage(
        id_, id_, "content", "fixture", route,
        UniversalDocument(elements=[UniversalElement(id_, widget_type="html", settings={"html": markup})]),
        source_url=source_url, source_aliases=aliases,
    )


def test_static_package_localizes_assets_and_tracks_link_gaps(tmp_path):
    home = page("home", "/", "https://legacy.example/?page_id=4", """
        <a href="https://legacy.example/?page_id=5&amp;utm=archive#introduction">Guide</a>
        <a href="/guides/migrate/#missing">Missing anchor</a>
        <a href="/removed/">Old page</a>
        <a href="https://other.example/guides/migrate/">External guide</a>
        <img src="/uploads/photo.png" alt="Preserved description"
             srcset="/uploads/photo.png 1x, https://legacy.example/uploads/photo-retina.png 2x">
        <a href="/uploads/photo.png">Open image</a>
        <img src="https://other.example/remotely-hosted.png" alt="Missing offline">
        <div style="background-image:url('/uploads/photo.png')"></div>
    """)
    guide = page("guide", "/guides/migrate/", "https://legacy.example/?page_id=5",
                 '<h2 id="introduction">Introduction</h2><img src="assets/export/diagram.png" alt="Diagram">',
                 ("https://legacy.example/resources/migrate/",))
    media = tmp_path / "mirror"
    (media / "uploads").mkdir(parents=True)
    (media / "uploads" / "photo.png").write_bytes(b"fallback fixture")
    (media / "legacy.example" / "uploads").mkdir(parents=True)
    (media / "legacy.example" / "uploads" / "photo.png").write_bytes(b"local fixture")
    (media / "uploads" / "photo-retina.png").write_bytes(b"retina fixture")
    site = SiteExport("wpbakery", "test", [home, guide], assets={"assets/export/diagram.png": b"embedded fixture"})
    output = tmp_path / "site"
    report = convert_site(site, "bootstrap", BootstrapConverter(), output, static_package=True, asset_dir=media)

    index = (output / "index.html").read_text()
    nested = (output / "guides/migrate.html").read_text()
    assert 'href="guides/migrate.html?utm=archive#introduction"' in index
    assert 'href="https://other.example/guides/migrate/"' in index
    assert "https://other.example/remotely-hosted.png" not in index
    assert 'alt="Preserved description"' in index and 'alt="Missing offline"' in index
    assert " 1x, assets/media/" in index and " 2x" in index
    assert 'href="assets/media/' in index and '.png">Open image</a>' in index
    assert "background-image:url(&quot;assets/media/" in index
    assert 'src="../assets/export/diagram.png"' in nested
    assert "../assets/vendor/bootstrap-5.3.9/bootstrap.bundle.min.js" in nested
    assert "cdn.jsdelivr.net" not in index and "cdnjs.cloudflare.com" not in nested
    assets = report["static_package"]["assets"]
    assert all((output / path).is_file() for path in assets)
    assert (output / "assets/export/diagram.png").read_bytes() == b"embedded fixture"
    assert {file.read_bytes() for file in (output / "assets/media").glob("*.png")} == {b"local fixture", b"retina fixture"}

    offline = report["pages"][0]["offline"]
    assert offline["verified_anchors"] == 1
    assert offline["missing_anchors"] == ["/guides/migrate/#missing"]
    assert offline["missing_links"] == ["/removed/"]
    assert offline["unbundled_assets"] == ["https://other.example/remotely-hosted.png"]

    redirects = json.loads((output / "redirects.json").read_text())["redirects"]
    by_source = {item["from"]: item["to"] for item in redirects}
    assert by_source["/?page_id=4"] == "/index.html"
    assert by_source["/?page_id=5"] == "/guides/migrate.html"
    assert by_source["/resources/migrate/"] == "/guides/migrate.html"
    assert {item["status"] for item in redirects} == {301}


def test_static_preview_and_media_paths_do_not_escape_source_directory(tmp_path):
    root = tmp_path / "media"
    root.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"private fixture")
    (root / "escape.png").symlink_to(outside)
    (root / "settings.txt").write_text("not an image")
    (root / "alias.png").symlink_to(root / "settings.txt")
    home = page("home", "/", "", '<img src="/escape.png" alt=""><img src="/alias.png" alt="">')
    site = SiteExport("bricks", "test", [home])
    output = tmp_path / "output"
    report = convert_site(site, "bootstrap", BootstrapConverter(), output, dry_run=True,
                          static_package=True, asset_dir=root)
    assert not output.exists()
    assert report["pages"][0]["offline"]["unbundled_assets"] == ["/alias.png", "/escape.png"]
    assert not any(Path(path).suffix == ".png" for path in report["static_package"]["assets"])


def test_static_package_localizes_extensionless_remote_images_from_host_mirror(tmp_path):
    source = "https://images.example/photos/portrait?width=900&quality=85#detail"
    home = page("home", "/", "", f"""
        <img src="{source}" alt="Portrait" srcset="{source} 1x">
        <div style="background-image:url('{source}')"></div>
    """)
    mirror = tmp_path / "mirror"
    host_folder = mirror / "images.example/photos"
    host_folder.mkdir(parents=True)
    (host_folder / "portrait.jpg").write_bytes(b"host-specific fixture")
    (mirror / "photos").mkdir()
    (mirror / "photos/portrait.jpg").write_bytes(b"another host's fixture")
    site = SiteExport("bricks", "test", [home])
    output = tmp_path / "site"

    report = convert_site(site, "bootstrap", BootstrapConverter(), output,
                          static_package=True, asset_dir=mirror)

    checks = report["pages"][0]
    asset, = checks["offline"]["media"]
    assert asset.startswith("assets/media/") and asset.endswith(".jpg")
    assert (output / asset).read_bytes() == b"host-specific fixture"
    markup = (output / "index.html").read_text()
    local_url = f"{asset}?width=900&amp;quality=85#detail"
    assert f'src="{local_url}" alt="Portrait"' in markup
    assert f'srcset="{local_url} 1x"' in markup
    assert f'background-image:url(&quot;{local_url}&quot;)' in markup
    assert checks["remote_images"] == checks["offline"]["unbundled_assets"] == []
    assert checks["generated_counts"]["images"] == 1


def test_static_package_leaves_unresolved_extensionless_remote_images_in_preflight(tmp_path):
    image_names = ["ambiguous", "escape", "folder/", "missing", "unsupported", "wrong-host"]
    urls = [f"https://images.example/photos/{name}" for name in image_names]
    stylesheet = "https://images.example/photos/styles"
    markup = "".join(f'<img src="{url}" alt="Demo">' for url in urls)
    markup += f'<link rel="stylesheet" href="{stylesheet}">'
    home = page("home", "/", "", markup)
    mirror = tmp_path / "mirror"
    host_folder = mirror / "images.example/photos"
    host_folder.mkdir(parents=True)
    (host_folder / "ambiguous.jpg").write_bytes(b"first fixture")
    (host_folder / "ambiguous.png").write_bytes(b"second fixture")
    (host_folder / "folder.jpg").write_bytes(b"not a file URL")
    (host_folder / "unsupported.svg").write_bytes(b"not an implicit fallback")
    (host_folder / "styles.jpg").write_bytes(b"not a stylesheet")
    (mirror / "photos").mkdir()
    (mirror / "photos/wrong-host.jpg").write_bytes(b"unscoped fixture")
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"outside fixture")
    (host_folder / "escape.jpg").symlink_to(outside)
    site = SiteExport("bricks", "test", [home])

    report = convert_site(site, "bootstrap", BootstrapConverter(), tmp_path / "site",
                          static_package=True, asset_dir=mirror)

    checks = report["pages"][0]
    assert checks["remote_images"] == urls
    assert checks["offline"]["unbundled_assets"] == sorted([*urls, stylesheet])
    assert checks["offline"]["media"] == []
