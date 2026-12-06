# Translation Bridge 5.6.5

Classic Oxygen page JSON preserves shared class assignments, native section
padding at the exported desktop and supported responsive breakpoints, and
Media Library image URLs and alt text in Bootstrap and Gutenberg output.
Heading conversion preserves the native default and explicitly selected levels.
The same native-format regression fixture exercises both runtimes.

Bring over shared class definitions from the Oxygen site settings and stage
referenced images locally when the destination requires offline assets.

Install the ZIP as a WordPress theme or use the source checkout for the
standalone Python CLI. The
[migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks the wider compatibility work.
