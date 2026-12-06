# Translation Bridge 5.6.7

The standalone Oxygen 6 converter accepts a native site settings JSON file
alongside a page JSON or WordPress WXR. It restores supported shared class
assignments, color and spacing variables, and responsive padding in Bootstrap
and Gutenberg output. Explicit Oxygen paragraph tags survive Bootstrap
conversion.

Pass the matching settings export with --oxygen-settings in the transform-site
command. Preflight still lists unresolved selectors and unsupported styles
such as conditional or nested selectors. Supply a local media mirror when the
destination needs assets offline.

Install the ZIP as a WordPress theme or use the source checkout for the
standalone Python CLI. The
[migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks the wider compatibility work.
