# Translation Bridge 5.5.0

## Elementor and Divi site packages

- Convert native Elementor website templates with mixed legacy and Atomic
  content. Supported shared classes, variables, defaults, and responsive
  rules carry over to WordPress and Bootstrap.
- Convert Divi 5 Theme Builder exports. The site manifest tracks layout
  assignments and shared slots. Supported presets and variables carry over,
  and an optional Component Manager export supplies component definitions.
- Use `transform-site --wordpress-package` to generate an installable block
  theme and WordPress content import. The optional package helper uploads
  available images to Media Library, rewrites their references, and maps
  block navigation menus and linked pages to the destination IDs.
- Use `transform-site --static-package` for offline Bootstrap 5.3.9 with
  local assets and a redirect map. For WordPress or Bootstrap, use
  `--asset-dir` to supply an image mirror.

## Installation

Install the release ZIP as a WordPress theme. The release verification
baseline is WordPress 7.1.5 and PHP 8.4. The theme ZIP ships the production
admin assets. Use the standalone CLI from the repository to generate
site packages.

Preflight identifies unavailable media and builder-dependent forms, queries,
template rules, and commerce behavior that need destination setup. See the
[migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
for pending native exports and broader PHP whole-site coverage.
