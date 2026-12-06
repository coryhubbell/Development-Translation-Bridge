# Translation Bridge 5.6.8

Elementor Website Template kits exported with WordPress Plain permalinks now
assign distinct routes to pages and posts, including those with the same title.
The standalone Bootstrap converter resolves links using the source `page_id` or
`p` value and retains other query parameters and fragments. Offline Bootstrap
packages also record redirects from the original WordPress URLs.

Named permalinks and standalone Elementor header JSON continue to import.
Review Theme Builder placement against the source site. Elementor Pro 4.3.1
exports the general include condition in the kit and omits page-specific
exclusions. Recreate those exclusions from the source site's conditions.

Install the ZIP as a WordPress theme or use the source checkout for the
standalone Python CLI. The
[migration audit](https://github.com/coryhubbell/Development-Translation-Bridge/issues/81)
tracks compatibility work.
