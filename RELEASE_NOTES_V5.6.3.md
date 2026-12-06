# Translation Bridge 5.6.3

Offline Bootstrap packages now resolve extensionless remote image URLs
from a local media mirror. Place the raster file under the source hostname
and append its file extension to the source path. For example, mirror
`https://images.example/photos/banner` at
`media-mirror/images.example/photos/banner.jpg` and pass that mirror with
`--asset-dir`. The converter preserves the image bytes and URL query and
fragment. Missing or ambiguous files remain in preflight.

Install the ZIP as a WordPress theme or use the source checkout for the
standalone Python CLI. The
[migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks additional compatibility work.
