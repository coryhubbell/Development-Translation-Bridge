# Translation Bridge 5.6.9

The standalone Python converter accepts native SiteOrigin Page Builder layout
JSON and WordPress WXR. It renders supported text, Custom HTML, and image
widgets for Bootstrap and Gutenberg. The standard WordPress WXR path also
renders supported widgets in draft previews and preserves the original export
in restore packages.

Use `devtb transform-site siteorigin bootstrap <layout.json-or-site.xml>`.
Supply the source site's mobile breakpoint in pixels with
`--siteorigin-mobile-width`. When it is omitted, SiteOrigin conversion uses
780 px and reports the assumption. For an offline preview, add
`--static-package --asset-dir <mirror>`.

Review unsupported widgets, mixed WordPress content, tablet and global styles,
and media or runtime dependencies identified by preflight. Restore an original
WXR with the required SiteOrigin plugins and source site settings.

The ZIP is the WordPress theme package. The standalone SiteOrigin converter is
available in the Python source checkout. The
[migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks compatibility work.
