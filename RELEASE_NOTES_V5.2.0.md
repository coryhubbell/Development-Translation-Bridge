# Translation Bridge 5.2.0

## Mixed Elementor exports

Pages with both legacy widgets and Atomic elements retain their content and
sibling order, even when the two formats are nested inside one another.

## Native Divi exports

The Python CLI and WordPress translator accept Divi 4 and Divi 5 page and
library JSON. Library layouts appear in export order. Converted contact forms
retain their labels and submit text so you can rebuild the form on the destination.
The WordPress Bootstrap route links to hosted videos.

## Installation

Install the release ZIP as a WordPress theme and activate it. The standalone
CLI is available from the repository.

- WordPress 5.8 or later
- PHP 8.1 or later
