# Translation Bridge 5.3.0

## Native site migration

The standalone CLI converts native builder exports to Gutenberg block markup
or Bootstrap 5.3.9 HTML. Each migration bundle includes a site manifest and
preflight report. These record layout routes, content counts, media and links,
and features that need destination setup. Thrive archives can supply bundled
raster media. Gutenberg media files can be uploaded and relinked in WordPress.

| Source | Exports verified in Gutenberg and Bootstrap |
| --- | --- |
| Bricks | Native 2.4.5 template JSON and a 26-template Global Export ZIP. Exact 2.4.6 exports remain open. |
| Kadence | A native Kadence Blocks 3.9.2 Free page captured on WordPress 7.1.5. Pro layouts and query/filter behavior remain open. |
| WPBakery | Published builder shortcodes with responsive CSS and a public WordPress export. A synthetic fixture checks custom breakpoints on both destinations. An exact 9.2 export remains open. |
| Beaver Builder and Themer | Builder Lite 2.11.2.2 WordPress and template exports, plus bundled Themer 1.4.30 layouts. A fixture checks Themer placement metadata. Builder 2.12 and live exports from current Themer remain open. |
| Oxygen 6 | Native Oxygen 6.2.3 WXR and stored page JSON. A separate settings and design-system export remains open. |
| Avada | Archived Hosting demo WXR. Both destinations preserve media references. The current Avada One and exact Classic versions remain open. |
| Thrive Architect | Landing-page and regular-content ZIPs produced by the 3.9.3 exporters from native Thrive layouts. Exports from the current editor remain open. |

The WordPress theme ZIP provides the Visual Interface and authenticated page
translation API. Use the repository's standalone CLI for whole-site migration.

## Installation

Install the release ZIP as a WordPress theme.

- WordPress 5.8 or later
- PHP 8.1 or later
