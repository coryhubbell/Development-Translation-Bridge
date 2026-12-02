# Developer walkthrough

[Back to the README](../README.md) · [User walkthrough](user-guide.md) ·
[Contributing](../CONTRIBUTING.md)

Use this guide to run the project locally, call its REST and Python APIs,
and contribute an adapter or converter change.

## Local setup

The WordPress runtime requires PHP 8.1 or later. Install Composer 2, Python
3.11 for test parity, and Node 20.19.0, 22.13.0, or 24 for the admin build.
The Python CLI supports Python 3.9 or later. Install PHP DOM for XML inputs
and PHP ZIP for archives. Docker is optional for a local WordPress site.

```bash
git clone https://github.com/coryhubbell/Development-Translation-Bridge.git translation-bridge
cd translation-bridge
python3.11 -m venv .venv
source .venv/bin/activate
make composer-install
make python-install PYTHON=python
make admin-build
```

Run a conversion from the repository root to check the CLI and its Python imports.

```bash
mkdir -p build
./devtb --version
./devtb list-frameworks
./devtb validate elementor tests/fixtures/elementor/simple-page.json
./devtb transform elementor gutenberg tests/fixtures/elementor/simple-page.json \
  -o build/developer-gutenberg.html
```

### WordPress and the Visual Interface

1. Copy `.env.example` to `.env` for a fresh local checkout. Keep the
   database and debug defaults confined to local development.
2. Run `docker compose up -d` and finish WordPress setup at
   `http://localhost:8080`. The Compose file mounts the repository as the
   DevelopmentTranslation Bridge theme. Activate it under **Appearance →
   Themes**.
3. Open **Visual Interface** as an administrator. The theme uses the built
   `admin/dist/` assets. With `WP_DEBUG=true` and a reachable Vite server,
   run `make admin-dev` in another terminal for live updates. The default
   Vite port is 3000.
4. Convert a page or upload the sample Elementor ZIP from the [user
   walkthrough](user-guide.md#run-a-reproducible-site-migration). Use a
   Gutenberg or Bootstrap target and confirm the downloaded site report.

For a WordPress installation outside Docker, copy or symlink the source
checkout into `wp-content/themes/development-translation-bridge` after the
admin build. See the [Docker setup guide](../DOCKER_SETUP.md) for environment
variables and port overrides.

## Architecture and source map

The standalone CLI and WordPress runtime share the shape defined in the
[universal interchange schema](../schema/universal-element.schema.json).
Each runtime parses native content and emits its own destination format.
The Python CLI can use registered pair transforms or the universal
converter path. Read its fidelity output when a conversion falls back to
content extraction. Site adapters also account for document routes,
available media, source dependencies, and features requiring manual work.

| Area | Where to start |
| --- | --- |
| WordPress theme and REST endpoints | [Theme entry point](../functions.php), [API v2 controller](../includes/class-devtb-api-v2.php), and [authentication](../includes/class-devtb-auth.php) |
| Visual Interface | [React admin](../admin/src), [editor state](../admin/src/store/editorStore.ts), and [site upload control](../admin/src/components/SideBySideEditor.tsx) |
| PHP page conversion | [Translator](../translation-bridge/core/class-translator.php), [parser factory](../translation-bridge/core/class-parser-factory.php), and [converter factory](../translation-bridge/core/class-converter-factory.php) |
| PHP site conversion | [Site dispatch and report assembly](../translation-bridge/core/class-site-migration.php), [native adapters](../translation-bridge/parsers), and [bounded archive reader](../translation-bridge/utils/class-site-archive.php). WPBakery WXR dispatches through the translator. |
| Python conversion | [CLI dispatch and fidelity reporting](../src/translation_bridge/cli.py), [parsers](../src/translation_bridge/parsers), and [converters](../src/translation_bridge/converters) |
| CLI site and package output | [Site profiles and reports](../src/translation_bridge/site_migration.py), [WordPress import generator](../src/translation_bridge/wordpress_package.py), and [offline Bootstrap packaging](../src/translation_bridge/static_package.py) |
| Regression tests | [Shared fixtures](../tests/fixtures), [PHP site runtime tests](../tests/Unit/NativeSiteRuntimeTest.php), [Python site tests](../tests/python/test_site_conversion.py), and [interchange tests](../tests/Unit/UniversalInterchangeTest.php) |

[Conversion pipeline Mermaid source](diagrams/conversion-pipeline.mmd) ·
[Engine consolidation RFC](RFC-5.0-engine-consolidation.md)

## REST API

With the theme active, the base URL is `/wp-json/devtb/v2/`.
`GET /status` and `GET /frameworks` are public. For conversion, send an
API key in the `Authorization: Bearer` header. The Visual Interface uses
the signed-in WordPress session and a REST nonce. An administrator can create
keys through `POST /api-keys` using authenticated WordPress credentials.
See [API authentication and endpoints](api-v2.md#authentication).

Set `WP_URL` to the staging WordPress base URL and load your existing
`DEVTB_API_KEY` from your environment. The examples use `curl` and `jq`.

```bash
WP_URL=https://staging.example.com
API="${WP_URL%/}/wp-json/devtb/v2"
mkdir -p build

curl --fail-with-body --silent --show-error "$API/status"
curl --fail-with-body --silent --show-error "$API/frameworks"
```

For a single page, put the file contents in the JSON request's `content`
field. Read the converted markup from `result`.

```bash
jq -n --rawfile content tests/fixtures/elementor/simple-page.json \
  '{source:"elementor", target:"gutenberg", content:$content}' |
  curl --fail-with-body --silent --show-error "$API/translate" \
    -H "Authorization: Bearer $DEVTB_API_KEY" \
    -H 'Content-Type: application/json' \
    --data-binary @- > build/page-response.json

jq -er '.result' build/page-response.json > build/rest-gutenberg.html
```

For a supported ZIP, send its original bytes as a base64 data URL and include
its source filename. This example sends the repository's Elementor kit.

```bash
kit=tests/fixtures/elementor/mixed-elementor-4.4.2-kit.zip
base64 < "$kit" | tr -d '\r\n' |
  jq -Rs --arg name "$(basename "$kit")" \
    '{source:"elementor", target:"bootstrap",
      content:("data:application/zip;base64," + .),
      options:{site_filename:$name}}' |
  curl --fail-with-body --silent --show-error "$API/translate" \
    -H "Authorization: Bearer $DEVTB_API_KEY" \
    -H 'Content-Type: application/json' \
    --data-binary @- > build/site-response.json

jq -e '.stats.site.manifest.pages' build/site-response.json
jq -e '.stats.site.preflight' build/site-response.json
```

Send WXR, DAT, JSON, or saved text exports as text rather than ZIP data.
When the source is Divi Theme Builder JSON, you can add the companion
export as JSON text in `options.divi_components`. Set `source` or
`target` to `universal` to bridge a page through the canonical
interchange document. Use the [full API reference](api-v2.md) for
validation, jobs, saved translations, and rate limits.

## Python API

The package can be used directly when you want to process content in Python.
Run the following from the repository root after installing the Python package.

```python
from pathlib import Path

from translation_bridge.converters.gutenberg import GutenbergConverter
from translation_bridge.parsers.elementor import ElementorParser

source = Path("tests/fixtures/elementor/simple-page.json")
document = ElementorParser().parse_file(str(source))
markup = GutenbergConverter().convert(document.to_dict())

output = Path("build/python-gutenberg.html")
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(markup, encoding="utf-8")
```

Use the CLI for built-in route mapping, package generation, and preflight.
Use [the Python interchange module](../src/translation_bridge/interchange.py)
if an integration needs to bridge the normalized component and document shapes.

## Tests and packaging

| Task | Command from the repository root |
| --- | --- |
| PHP test suite | `make test-php` |
| PHP site runtime tests | `vendor/bin/phpunit --no-coverage tests/Unit/NativeSiteRuntimeTest.php` |
| Python test suite | `make test-python PYTHON=python` |
| Python site conversion tests | `python -m pytest tests/python/test_site_conversion.py -q` |
| Dual-runtime smoke cases | `make e2e-smoke PYTHON=python` |
| Admin lint and build | `make admin-lint admin-typecheck admin-build` |
| Build and inspect a local theme ZIP | `make release-package-smoke` |
| Local release checks | `make verify PYTHON=python` |

Run `make admin-install` before admin lint or type checking on a fresh
checkout. CI runs PHP 8.1–8.5, Python 3.11, the dual-runtime smoke cases,
Node build jobs, and the theme ZIP smoke test. [CI workflow](../.github/workflows/ci.yml)

The [theme packaging script](../scripts/build-release-package.sh) bundles
the production admin and WordPress runtime. Run `make release-package-smoke`
for a local installable archive. The [release workflow](../.github/workflows/release.yml)
can publish a public release when a version tag is pushed. Contributors can
test packages locally before submitting a PR.

## Contribute a parser or converter change

<!-- Diagram source lives in docs/diagrams/contribution-workflow.mmd. -->

```mermaid
flowchart TD
    accTitle: Contribution and verification workflow
    accDescr: Start from a reproducible fixture, update the owning adapter, verify the normal entry points and submit a pull request with the results.
    report["Reproduce using a permitted fixture"] --> locate["Trace the parser, converter or site adapter"]
    locate --> change["Make the focused change"]
    change --> tests["Run focused tests and check content fidelity"]
    tests --> runtime{"Does it affect WordPress output?"}
    runtime -->|Yes| wordpress["Install the theme and try the regular workflow"]
    runtime -->|No| verify["Run project verification"]
    wordpress --> verify
    verify --> pull["Open a PR with fixtures, results and limitations"]
```

1. Start with a small export you have permission to share. Record the source
   builder version, export format, destination, and the command or UI steps.
2. Find the smallest adapter responsible for the behavior. A parser owns
   native input, a converter owns target markup, and a site adapter owns
   document boundaries, routes, assets, and migration reporting.
3. Use the [universal schema](../schema/universal-element.schema.json)
   for fields shared by both runtimes. If you add a framework, register
   the appropriate PHP parser or converter and Python CLI route. Keep
   framework keys consistent with the docs and the Visual Interface.
4. Use a focused regression fixture when existing tests would miss the
   behavior. For a site, verify document inventory and compare headings,
   links, media, routes, and rebuild reporting. For a PHP path, check
   the installed theme or REST entry point as appropriate.
5. Run the relevant suites and `make verify`. In the PR, link applicable
   fixtures, list checks you ran, and identify any unsupported content that
   still needs destination setup.

The editable diagrams live under [docs/diagrams](diagrams). When you revise
one, update the corresponding fenced Mermaid block in the README or guide
and preview it on GitHub. [GitHub Mermaid syntax](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-diagrams)
