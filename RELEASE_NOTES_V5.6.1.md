# Translation Bridge 5.6.1

Divi 5 Theme Builder imports now resolve reusable components from native
Components Manager JSON and from component libraries embedded in exported
layouts. The fix applies to the standalone CLI and the WordPress converter.

Previews render the shared component value. When an instance uses a local
attribute override, preflight identifies the component and flags the override
for manual review. Existing flat component libraries continue to work.

Install the release ZIP as a WordPress theme. Use the source checkout for
the standalone Python CLI. The [migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks the wider compatibility work.
