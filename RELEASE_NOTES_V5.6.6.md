# Translation Bridge 5.6.6

The standalone converter carries supported row and column padding from native
Beaver Builder site exports into Bootstrap and Gutenberg output. Responsive
rules use Beaver's default 1200, 992, and 768 px breakpoints. Native page and
template exports omit site-wide breakpoint settings. Verify any custom
breakpoints against the source site and review any unsupported values listed
in preflight.

Standalone Gutenberg block markup retains paragraph structure, inline emphasis
and links, and image alt text in Bootstrap output. The image URL still needs
to point to an approved local asset for offline use.

Install the ZIP as a WordPress theme or use the source checkout for the
standalone Python CLI. The
[migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks the wider compatibility work.
