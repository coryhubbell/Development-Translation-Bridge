# Translation Bridge 5.4.0

## WordPress theme

The Visual Interface and authenticated REST API convert native Oxygen 6 page
JSON and WPBakery WordPress WXR to Gutenberg or Bootstrap. Oxygen 6 preserves
semantic headings, links, images, captions, and lists. WPBakery keeps exported
pages as separate sections in one result. Its response includes a site manifest
and preflight entries for responsive CSS and builder-dependent behavior.

## Standalone CLI

- Use `transform-site --wordpress-package` to produce a WordPress WXR, an
  installable block theme, and import steps. Use `--block-theme` to pair native
  content WXR with its separate Site Editor export. Generated builder pages
  import as drafts. Review menu references when WordPress remaps navigation IDs.
- Use `transform-site --static-package` to bundle Bootstrap 5.3.9, Font Awesome
  fonts, source-bundled media, and media from an optional local mirror. Configure
  the destination host using the generated `redirects.json` and review
  unresolved links, anchors, and unavailable media in preflight.

Both packages include a site manifest and a preflight report. Forms, queries,
conditional templates, and commerce integrations can need destination setup.
See the [migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
for pending native builder exports and wider WordPress runtime coverage.

## Installation

Install the release ZIP as a WordPress theme. The declared minimums are
WordPress 5.8 and PHP 8.1. The release verification baseline is WordPress
7.1.5. Use the standalone CLI from the repository to generate migration packages.
