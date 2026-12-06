# Translation Bridge 5.6.10

The standalone converter accepts Breakdance 3.0.3 saved layout or post-meta
JSON and WordPress WXR. It converts supported headings, rich text, images, and
responsive spacing to Bootstrap or Gutenberg. The standard WordPress WXR
path also renders supported Breakdance layouts when a page body is empty.
Preflight records unreadable layouts and mixed WordPress body content for
manual review.

```sh
./devtb transform-site breakdance bootstrap layout.json -o build/breakdance
./devtb transform-site wordpress gutenberg site.xml --wordpress-package \
  --asset-dir media-mirror -o build/breakdance-restore
```

For a static package with local images, add `--static-package` and supply a
media mirror. To restore a native WordPress export, keep the generated package
theme active and choose Keep Theme in Breakdance. The import helper uses the
supplied images to update supported builder references to destination media.

Review global styles, custom breakpoints, reusable templates, dynamic elements,
and unbundled images on each migration. The downloadable ZIP is the WordPress
theme. Use the source checkout for the standalone converter.
[Migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
