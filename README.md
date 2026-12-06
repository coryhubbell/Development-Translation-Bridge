# DevelopmentTranslation Bridge

Translate WordPress builder exports into editable Gutenberg blocks, Bootstrap
HTML, or another supported builder format. Use the WordPress Visual Interface
to convert an export and review the result, or use the standalone CLI to build
an importable WordPress site or an offline Bootstrap bundle.

[![CI](https://github.com/coryhubbell/Development-Translation-Bridge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/coryhubbell/Development-Translation-Bridge/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/coryhubbell/Development-Translation-Bridge)](https://github.com/coryhubbell/Development-Translation-Bridge/releases/latest)
[![License](https://img.shields.io/badge/license-GPL--2.0%2B-green.svg)](LICENSE)

[Download the WordPress theme](https://github.com/coryhubbell/Development-Translation-Bridge/releases/latest) ·
[User walkthrough](docs/user-guide.md) ·
[Developer walkthrough](docs/developer-guide.md) ·
[Supported exports](#supported-frameworks)

## Choose your workflow

<!-- Diagram source lives in docs/diagrams/migration-paths.mmd. -->

```mermaid
flowchart TD
    accTitle: Choose a Translation Bridge workflow
    accDescr: The WordPress theme previews and converts exports. The command line converts files and creates installable WordPress and offline Bootstrap packages.
    source["Native builder export"] --> choice{"What do you need?"}
    choice -->|Preview in WordPress| visual["Visual Interface"]
    choice -->|Convert one file| page["CLI transform"]
    choice -->|Migrate a site| site["CLI transform-site"]
    visual --> combined["Combined result and site report"]
    page --> output["Converted file"]
    site --> wordpress["Gutenberg files or WordPress import"]
    site --> bootstrap["Bootstrap pages or offline bundle"]
    combined --> review["Review output before publishing"]
    output --> review
    wordpress --> review
    bootstrap --> review
```

| I want to | Start here |
| --- | --- |
| Convert and preview a page or site in WordPress | Install the theme and open **Visual Interface**. |
| Convert a single file without WordPress | Run `./devtb transform`. |
| Import pages, templates, and available media into another WordPress site | Run `./devtb transform-site` with `--wordpress-package`. |
| Publish a static site with Bootstrap, local media, and a redirect map | Run `./devtb transform-site` with `--static-package`. |
| Integrate conversion into a service | Use the authenticated [REST API](#rest-api) or the [Python API](docs/developer-guide.md#python-api). |

## Quick start

### Convert an export in WordPress

1. Download the `development-translation-bridge-*.zip` theme under **Assets** on the [latest release](https://github.com/coryhubbell/Development-Translation-Bridge/releases/latest).
2. On a staging WordPress site, open **Appearance → Themes → Add New → Upload Theme**. Upload and activate DevelopmentTranslation Bridge.
3. Open **Visual Interface**, select the source builder, and choose **Gutenberg** or **Bootstrap** as the target.
4. Use **Open site export** for a supported site file, such as an Elementor Website Template ZIP. Paste page content into the source editor for a single-page conversion. Choose **Translate**.
5. Review the output and download the site report when available. For a Gutenberg page, paste the converted block markup into the WordPress code editor, switch back to the visual editor, and save it as a draft.

The theme returns combined markup with separate sections for supported site
exports. Use the CLI when you need individual pages, a WordPress import package,
or a standalone static site. [Full WordPress walkthrough](docs/user-guide.md#convert-in-wordpress)

![Translation Bridge Visual Interface showing source and target editors with a preview](docs/images/admin-visual-interface.png)

### Convert a file from the CLI

The standalone CLI comes with the source repository. These commands use
Python 3.9 or later and a sample included in the clone.

```bash
git clone https://github.com/coryhubbell/Development-Translation-Bridge.git translation-bridge
cd translation-bridge
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
mkdir -p build
./devtb transform elementor gutenberg tests/fixtures/elementor/simple-page.json -o build/page-gutenberg.html
```

Open `build/page-gutenberg.html` in a text editor to see the generated blocks.
Use `./devtb analyze elementor tests/fixtures/elementor/simple-page.json` to
inspect the source before converting it.

### Build a site migration package

Replace `kit.zip` with your Elementor Website Template ZIP. For another builder,
choose the framework key and the corresponding export format from the table
below.

```bash
./devtb transform-site elementor gutenberg kit.zip --wordpress-package -o build/wordpress
./devtb transform-site elementor bootstrap kit.zip --static-package -o build/bootstrap
```

- For WordPress, open `build/wordpress/wordpress/IMPORT.md` and follow the instructions for the generated block theme and `content.xml`. Converted pages import as drafts.
- For Bootstrap, run `python3 -m http.server --bind 127.0.0.1 --directory build/bootstrap 8000` and open `http://127.0.0.1:8000`. The package includes a local Bootstrap runtime and `redirects.json`.
- Add `--asset-dir media-mirror` to either command to supply local copies of images missing from the export. Review `site-manifest.json` for output paths and `preflight.json` for missing media, links, and features to rebuild.

[Step-by-step import, media, and offline checks](docs/user-guide.md#run-a-reproducible-site-migration)

## Supported frameworks

These are the framework keys and common inputs. Whole-site formats apply to
the listed WordPress or CLI workflow. Individual elements and exact builder
versions have their own coverage.

| Framework key | Common input | Whole-site export path |
| --- | --- | --- |
| `elementor`, `elementor-4` | Elementor JSON, including mixed legacy and Atomic content | Website Template ZIP in WordPress or the CLI |
| `divi`, `divi-5` | Divi 4 shortcodes or Divi 5 block markup, including native page and Library JSON | Divi Theme Builder JSON in WordPress or the CLI |
| `bricks` | Template JSON | Global Export ZIP or publisher ZIP with route CSV in WordPress or the CLI |
| `kadence` | Block markup or WordPress pattern JSON | ZIP collection in WordPress or files and directories in the CLI |
| `beaver-builder` | Beaver Builder and Themer layout data | WordPress WXR and native DAT in WordPress or the CLI |
| `breakdance` | Breakdance 3.0.3 saved layout or post-meta JSON | WordPress WXR with Breakdance metadata in the CLI |
| `wpbakery` | WPBakery shortcodes | WordPress WXR in WordPress or the CLI |
| `oxygen` | Classic Oxygen JSON, including legacy `ct_*` elements | Page conversion |
| `oxygen-6` | Native page JSON | Page JSON in WordPress. WordPress WXR requires the CLI. |
| `avada` | Avada Builder shortcodes | WordPress WXR or saved shortcodes in WordPress or the CLI |
| `thrive` | Thrive editor HTML | Landing-page ZIP, regular-content ZIP, or WordPress WXR in WordPress or the CLI |
| `gutenberg` | WordPress block markup | Native WXR and optional Site Editor theme ZIP in the CLI |
| `bootstrap` | Bootstrap HTML | Static site destination |

The v5.6.0 verification baseline was WordPress **7.1.5**, PHP **8.4**, and
Bootstrap **5.3.9**. Preflight can identify builder-specific forms, queries,
conditional templates, media, styling, and commerce features that need
destination work. [Verified versions and open migration cases](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)

## For developers

### Requirements

| Workflow | Requirements |
| --- | --- |
| Install the published theme ZIP | WordPress 5.8 or later and PHP 8.1 or later. Use PHP ZIP for archive intake. |
| Run the standalone CLI | Python 3.9 or later. PHP 8.1 or later is required for the PHP-backed `list-frameworks` and `validate` commands. |
| Develop or run CI checks locally | Composer 2, PHP 8.1 or later, Python 3.11, and Node **20.19.0**, **22.13.0+**, or **24+** for the admin build. Docker is optional for the WordPress integration. |

On a fresh clone, run `make verify` for dependency installation, the PHP and
Python suites, browser-independent conversion smoke tests, admin lint and
build checks, and a local theme ZIP smoke test. [Developer setup and contribution walkthrough](docs/developer-guide.md#local-setup)

### Architecture

<!-- Diagram source lives in docs/diagrams/conversion-pipeline.mmd. -->

```mermaid
flowchart TD
    accTitle: Translation Bridge conversion architecture
    accDescr: The PHP WordPress runtime and Python command line have their own adapters. Both use a shared universal content shape. Whole-site conversions also produce a manifest and preflight report.
    admin["Visual Interface or REST"] --> php["PHP translator"]
    cli["Standalone CLI"] --> python["Python translator"]
    php --> php_parser["PHP source adapter"]
    python --> py_parser["Python source adapter"]
    php_parser --> universal["Universal content schema"]
    py_parser --> universal
    universal --> target["Destination converter in the same runtime"]
    target --> output["Target content"]
    target --> reports["Site manifest and preflight for supported site exports"]
    output --> package["Optional CLI packages for WordPress or Bootstrap"]
```

The PHP theme and the Python CLI have separate runtime adapters and share the
universal interchange schema. The PHP runtime powers the Visual Interface
and REST API. The Python CLI also assembles WordPress import packages and
offline Bootstrap sites. [Architecture and source map](docs/developer-guide.md#architecture-and-source-map)

### REST API

The theme exposes endpoints under `/wp-json/devtb/v2/`. Start with
`GET /status` and `GET /frameworks`, then send a `POST /translate` request
with an API key or authenticated WordPress session. Supported site requests
include the migration report under `stats.site`.
[Runnable API examples](docs/developer-guide.md#rest-api) · [Full API reference](docs/api-v2.md)

## Documentation

| Guide | What it covers |
| --- | --- |
| [User walkthrough](docs/user-guide.md) | Export selection, WordPress conversion, import packages, offline Bootstrap, and troubleshooting |
| [Developer walkthrough](docs/developer-guide.md) | Local WordPress, CLI, API and Python examples, adapters, tests, builds, and contributions |
| [Mermaid source files](docs/diagrams) | Workflow, architecture, migration review, and contribution diagrams |
| [Changelog](CHANGELOG.md) and [GitHub releases](https://github.com/coryhubbell/Development-Translation-Bridge/releases) | Version history, release ZIPs, and changes |
| [Contributing](CONTRIBUTING.md) and [issue tracker](https://github.com/coryhubbell/Development-Translation-Bridge/issues) | How to report issues and propose changes |

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).
