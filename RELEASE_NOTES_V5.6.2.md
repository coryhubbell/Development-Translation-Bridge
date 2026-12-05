# Translation Bridge 5.6.2

Bricks template JSON and Global Export ZIPs now resolve shared components in the
Python CLI and WordPress converter. Preflight reports missing or cyclic
references and flags instance values and slot placement for review. Standalone
template preflight now lists native global variables.

Destination CSS and dynamic queries still require setup. The Divi 5 component
workflow continues to render the shared value and flag per-instance overrides
for manual review.

Install the ZIP as a WordPress theme or use the source checkout for the
standalone Python CLI. The [migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks the wider compatibility work.
