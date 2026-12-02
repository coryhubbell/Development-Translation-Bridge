# Translation Bridge 5.6.0

## Whole-site conversion in WordPress

Open native builder exports in the Visual Interface and convert them to
Gutenberg or Bootstrap. Each supported site export produces a combined
result with separate document sections and a downloadable manifest and
preflight report. The authenticated REST API returns the same reports.

- **Elementor and Divi** preserve supported shared styles, variables, routes,
  layout assignments, and bundled raster assets. Divi accepts an optional
  companion export with Component Manager definitions.
- **Bricks and Kadence** accept template and block exports and their supported
  ZIP collections. Bricks route maps connect generated sections and
  preflight reports template and builder dependencies.
- **Beaver Builder and Beaver Themer** accept native layout data and WordPress
  WXR. The report retains exported placement and identifies dynamic fields
  that need destination setup.
- **Avada and Thrive Architect** accept native site and layout exports. Avada
  reports Library sections and layout assignments. Thrive carries over
  exported landing-page sections, lightboxes, and supported bundled images.

## Installation

Install the release ZIP as a WordPress theme. The verification baseline is
WordPress 7.1.5, PHP 8.4, and Bootstrap 5.3.9. The repository's standalone CLI
builds separate page files, installable WordPress migration packages, and
offline Bootstrap bundles with redirects and localized media.

Preflight identifies unavailable media and builder-dependent forms, queries,
conditional templates, and commerce behavior that need destination setup.
See the [migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
for outstanding source versions and destination checks.
