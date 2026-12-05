# User walkthrough

[Back to the README](../README.md) · [Developer walkthrough](developer-guide.md) ·
[Download the WordPress theme](https://github.com/coryhubbell/Development-Translation-Bridge/releases/latest)

Use this guide to convert a page, move a site into Gutenberg, or build a
static Bootstrap site. Start with a copy of the original export, any available
media, and a staging destination where you can check the result.

## Choose the input and destination

| You have | You want | Use |
| --- | --- | --- |
| One page, template, or snippet | Editable Gutenberg markup or another builder's format | The Visual Interface or `devtb transform` |
| A supported builder site export | One result with every document and a migration report | **Open site export** in the Visual Interface |
| A builder site export | Separate Gutenberg files, a block theme, and a WordPress content import | `devtb transform-site` with `--wordpress-package` |
| A builder site export | A deployable HTML folder with local assets and redirects | `devtb transform-site` with `--static-package` |
| A native WordPress content export | A WordPress-to-WordPress move | Gutenberg to Gutenberg with `--wordpress-package` and an optional Site Editor ZIP |

A WordPress **WXR** file is the XML file from **Tools → Export**. It can
contain builder-specific content or ordinary WordPress content. Choose the
source that created the content, such as `wpbakery` for a WPBakery WXR file.

## Convert in WordPress

1. Download `development-translation-bridge-*.zip` from the release's
   **Assets** and install it through **Appearance → Themes → Add New → Upload
   Theme**. Activate the theme on your staging site. The tested release setup
   uses WordPress 7.1.5 and PHP 8.4. Archive intake requires PHP ZIP.
2. Sign in as an administrator, open **Visual Interface**, and select the
   source builder and destination. Choose **Gutenberg** or **Bootstrap** to
   enable the supported site-upload workflows.
3. Paste the original page content or use **Open site export** for a
   supported file. Paste native Oxygen 6 page JSON and WPBakery WXR into the
   source pane. Keep the original name on Beaver Themer DAT files because
   it helps identify template types.
4. Select **Translate**. Review the generated code and preview. If
   **Download site report** appears, save it with the original export.
5. For Gutenberg, create a draft on the destination, open the editor menu
   and switch to **Code editor**, then paste the block markup. Return to
   the visual editor, check the blocks, save the draft, and reopen it.
6. For Bootstrap, use the preview to inspect the result. For a site you can
   serve offline, build a separate package using the CLI below.

The site report identifies document boundaries and any available routes,
assets, or assignments. The result in the Visual Interface is combined
markup. Use the site package when each converted source document should
become its own destination page. The site upload limit is 10 MB before
encoding. The server can impose a lower request limit.

## Prepare your export

| Source | What to export and keep together |
| --- | --- |
| Elementor | Include **Content** and **Settings & Configurations** in a Website Template ZIP. Keep its shared styles and variables with the pages. Choose `elementor-4` for Atomic input when using that framework key. Mixed kits can include both kinds of content. |
| Divi | For a site, use **Divi → Theme Builder → Portability** and keep the JSON. If a separate Component Manager export exists, use `--divi-components components.json` with `divi-5` in the CLI. For a single file or Library export, use `transform divi` for Divi 4 or `transform divi-5` for Divi 5. |
| Bricks | Keep the native template JSON or Global Export ZIP. A publisher ZIP can supply the Global Export and a `routes.csv` with `Template` and `Path` columns. Review inferred routes when your export has no route map. |
| Kadence | Save block markup or a WordPress pattern JSON. The theme accepts a ZIP of those files, and the CLI also accepts a directory. |
| WPBakery | Export WordPress WXR with page CSS metadata. For saved shortcode files in the CLI, keep a matching `.css` beside each file or add shared rules to `wpbakery.css`. |
| Beaver Builder and Themer | Keep the WordPress WXR or native template DAT. Keep original filenames and include any layout location metadata available in WXR. Review placement rules and dynamic fields on the destination. |
| Oxygen | Use native Oxygen 6 page JSON in WordPress. The CLI also reads Oxygen 6 WordPress WXR and can convert native templates and page records from it. Use `oxygen` for classic single-page content. |
| Avada | Keep WordPress WXR or saved Avada Builder shortcodes. Include original Library records when templates are in the export. |
| Thrive Architect | Keep native landing-page or regular-content ZIPs to retain available raster media. The theme and CLI also accept WordPress WXR or saved editor HTML. |

These paths cover the formats supported by the current release. Features
such as forms, dynamic queries, conditional templates, triggers, and
commerce can require destination work. [Exact versions tested and open cases](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)

## Run a reproducible site migration

This example uses the repository's two-page Elementor fixture and a bundled
sample image. It gives you an import package and an offline Bootstrap package
without requiring a live source site. Start with the [CLI setup](../README.md#convert-a-file-from-the-cli).

```bash
kit=tests/fixtures/elementor/mixed-elementor-4.4.2-kit.zip
mirror=build/media-mirror
mkdir -p "$mirror/wp-content/uploads/2026/12"
cp tests/fixtures/elementor/mixed-kit-image.png \
  "$mirror/wp-content/uploads/2026/12/bridge-kit-image-2.png"

./devtb transform-site elementor gutenberg "$kit" \
  --wordpress-package --asset-dir "$mirror" -o build/demo-wordpress

./devtb transform-site elementor bootstrap "$kit" \
  --static-package --asset-dir "$mirror" -o build/demo-bootstrap
```

Replace `"$kit"` with your own supported export. For your media mirror,
use the source URL path, such as
`media-mirror/wp-content/uploads/photo.jpg` for
`https://old-site.example/wp-content/uploads/photo.jpg`. Use
hostname-prefixed paths such as `media-mirror/old-site.example/wp-content/uploads/photo.jpg`
if assets from different domains reuse the same path. If a remote image URL
has no extension, the offline Bootstrap package can use a single raster
image at its hostname-prefixed path with the local file's extension appended.
For example, mirror `https://images.example/photos/banner` at
`media-mirror/images.example/photos/banner.jpg`.

### Read the migration reports

| File or field | What to review |
| --- | --- |
| `site-manifest.json` | Confirm the source format and document inventory. Compare `pages` with the original site. Check each `route` and `output`. |
| `preflight.json` | Compare source and generated counts for headings, links, and images when reported. Check `shortfalls`, `unresolved_links`, `remote_images`, and `rebuild`. |
| `issues` and `dependencies` | Identify shared styles, variables, assets, and features to recreate or supply. |
| `redirects.json` | Map known source URLs to static output paths. Apply the map using your hosting provider's redirect configuration and test the deployed routes. |

A matching count confirms that an item was emitted. Review the content,
layout, links, and widgets in the destination to catch differences in
behavior and appearance.

### Import into WordPress

1. Open `build/demo-wordpress/wordpress/IMPORT.md` and follow the generated
   instructions. They name the exact theme, content, and optional helper
   packaged with your site.
2. Upload and activate the generated block theme on the destination. Install
   the official WordPress Importer. If the package supplies
   `translation-bridge-package-import.zip`, install and activate it under
   **Plugins**, then import `content.xml` using **Tools → Translation
   Bridge Import**. Otherwise use **Tools → Import → WordPress**.
3. Review page drafts, navigation, and template parts. If the helper ran,
   check that bundled images are available in Media Library and menu links
   resolve to their destination pages. Deactivate the helper after the
   import is complete.
4. Save and reopen a representative Gutenberg page. Check headings,
   image alt text, links, forms, and layouts at phone and desktop widths.
   Publish the reviewed drafts and configure the homepage and permalinks
   as described in the generated instructions.

For a native WordPress move, keep **Tools → Export** content and the Site
Editor theme ZIP separate. This workflow uses the exported
`content.xml` and preserves the supplied theme files in the import package.

```bash
./devtb transform-site gutenberg gutenberg content.xml \
  --wordpress-package --block-theme site-theme.zip -o build/native-wordpress
```

### View the Bootstrap site offline

```bash
python3 -m http.server --bind 127.0.0.1 --directory build/demo-bootstrap 8000
```

Open `http://127.0.0.1:8000`. The package contains separate HTML files,
Bootstrap 5.3.9 CSS and JS, local icon fonts, and available source media. In
your browser's network panel, verify resources load from the local server.
Check page-to-page navigation, anchors, image references, media controls,
and responsive layout at phone, tablet, and desktop widths. Supply missing
media through the mirror and rerun the conversion before deploying.

## Review before publishing

<!-- Diagram source lives in docs/diagrams/site-validation.mmd. -->

```mermaid
flowchart TD
    accTitle: Stage and verify a site migration
    accDescr: Keep the original export, read the conversion reports, fix flagged items, and verify the destination before publishing.
    export["Export pages, settings and media"] --> convert["Convert to the chosen destination"]
    convert --> preflight["Review manifest and preflight"]
    preflight --> gaps{"Missing URLs, media or features?"}
    gaps -->|Yes| fix["Supply source assets or rebuild destination features"]
    fix --> stage["Test on a staging destination"]
    gaps -->|No| stage
    stage --> check{"Content, links and layout pass?"}
    check -->|Needs work| fix
    check -->|Yes| publish["Publish and confirm redirects"]
```

Use a staging review to verify the new destination does what visitors need.
Test representative pages and every critical flow, including navigation,
forms, checkout, search, and any templates with conditions. Recreate
source-dependent features called out in preflight. After publication, retest
legacy URLs against the deployed redirects.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The Visual Interface menu is missing | Activate the released theme under **Appearance → Themes** and sign in as an administrator. |
| The Visual Interface is blank on a source checkout | Build `admin/dist` with `make admin-build` or follow the [local admin setup](developer-guide.md#wordpress-and-the-visual-interface). |
| The file picker is unavailable | Select Gutenberg or Bootstrap and confirm the framework has a site upload path. For WPBakery WXR and Oxygen 6 page JSON, use the source editor. Use the CLI for Oxygen 6 WXR. |
| WordPress rejects an archive or a request is too large | Verify the native format, enable PHP ZIP for archives, and check the server and theme request limits. Use the CLI for a larger export. |
| Gutenberg shows block recovery | Check that the complete output was pasted in **Code editor**. Compare the affected block with the source and preserve the failing markup when reporting a bug. |
| Images are broken or links still reach the old site | Check the manifest and preflight. Supply the original media paths and any known routes, then rebuild the package. |
| A form or query is missing | Check `rebuild` for source-dependent features and configure an equivalent in the destination. |

For a reproducible issue, include the framework and version, export format,
target, command or WordPress steps, and a small export you have permission to
share. Remove credentials and customer information from the example.
[Issue tracker](https://github.com/coryhubbell/Development-Translation-Bridge/issues)
