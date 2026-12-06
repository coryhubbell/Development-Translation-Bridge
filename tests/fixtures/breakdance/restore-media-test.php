<?php

define('ABSPATH', __DIR__);
require $argv[1];

function require_test($condition, string $message): void {
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

$layout = json_decode(file_get_contents($argv[2]));
$section = $layout->root->children[0];
$image = $section->children[2]->data->properties->content->content->image;
$sourceUrl = $image->url;
$image->filename = 'stale-name.png';
$image->sizes->medium = (object) ['url' => $sourceUrl . '-medium', 'width' => 100, 'height' => 60];
$image->sizes->missing = (object) ['url' => $sourceUrl . '-missing'];
$image->attributes = (object) ['srcset' => $sourceUrl . ' 320w', 'sizes' => 'stale', 'title' => 'Keep title'];
$external = json_decode(json_encode($section->children[2]));
$external->data->properties->content->content->image->type = 'external_image';
$section->children[] = $external;
$raw = json_encode(['tree_json_string' => json_encode($layout), 'other' => 'Keep metadata']);
$metadata = [
    '_breakdance_data' => $raw,
    '_breakdance_css_file_paths_cache' => 'stale-css',
    '_breakdance_dependency_cache' => 'stale-dependencies',
];
$updates = 0;
$destinationUrl = 'https://destination.test/wp-content/uploads/local.png';

function get_post_meta($id, $key, $single) { return $GLOBALS['metadata'][$key] ?? ''; }
function update_post_meta($id, $key, $value) {
    ++$GLOBALS['updates'];
    $GLOBALS['metadata'][$key] = stripslashes($value);
    return true;
}
function delete_post_meta($id, $key) { unset($GLOBALS['metadata'][$key]); }
function wp_json_encode($value) { return json_encode($value); }
function wp_slash($value) { return addslashes($value); }
function wp_basename($path) { return basename($path); }
function get_attached_file($id) { return '/upload/local.png'; }
function wp_get_attachment_image_src($id, $size) {
    return match ($size) {
        'full' => [$GLOBALS['destinationUrl'], 320, 192, false],
        'medium' => [$GLOBALS['destinationUrl'] . '?size=medium', 100, 60, true],
        default => [$GLOBALS['destinationUrl'], 320, 192, false],
    };
}
function wp_get_attachment_image_srcset($id, $size) { return $GLOBALS['destinationUrl'] . ' 320w'; }
function wp_get_attachment_image_sizes($id, $size) { return '100vw'; }

$uploads = ['map' => ['id' => 53, 'url' => $destinationUrl]];
$bindings = ['ids' => [14 => 'map']];
$class = TranslationBridge\Package\BreakdanceMedia::class;
$warning = $class::rewrite(7, $bindings, $uploads);
require_test($warning === null, 'Unexpected restore warning');
require_test($class::rewrite(7, $bindings, $uploads) === null, 'Already localized image must not warn');
require_test($updates === 1 && count($metadata) === 1, 'Retry must reuse restored data and clear caches');

$saved = json_decode($metadata['_breakdance_data']);
$nodes = json_decode($saved->tree_json_string)->root->children[0]->children;
$localized = $nodes[2]->data->properties->content->content->image;
require_test($saved->other === 'Keep metadata', 'Unrelated metadata changed');
require_test($localized->id === 53 && $localized->url === $destinationUrl, 'Attachment ID or URL still points at source');
require_test($localized->filename === 'local.png' && $localized->alt === $image->alt, 'Filename or alt text differs');
require_test($localized->sizes->full->url === $destinationUrl && isset($localized->sizes->medium) &&
    !isset($localized->sizes->missing), 'Image sizes were not rebuilt from the destination');
require_test($localized->attributes->srcset === $destinationUrl . ' 320w' &&
    $localized->attributes->sizes === '100vw' && $localized->attributes->title === 'Keep title', 'Responsive attributes differ');
require_test($nodes[3] == $external, 'External image changed');

$metadata['_breakdance_data'] = $raw;
$missing = $class::rewrite(7, [], []);
require_test($metadata['_breakdance_data'] === $raw, 'Unmapped media metadata changed');
echo json_encode(['updates' => $updates, 'warning' => $warning, 'missing' => $missing]);
