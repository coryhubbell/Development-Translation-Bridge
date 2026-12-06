<?php

namespace TranslationBridge\Package;

if (!defined('ABSPATH')) {
    exit;
}

/** Localize Media Library image objects in a restored Breakdance document. */
final class BreakdanceMedia {
    private const META = '_breakdance_data';

    public static function rewrite(int $postId, array $bindings, array $uploads): ?string {
        $raw = get_post_meta($postId, self::META, true);
        $record = is_string($raw) ? json_decode($raw) : null;
        $json = $record->tree_json_string ?? null;
        $document = is_string($json) ? json_decode($json) : null;
        $nodes = $document->root->children ?? null;
        if (is_object($document->element ?? null)) {
            $nodes = [$document->element];
        }
        if (!is_array($nodes)) {
            return "Review the Breakdance layout on imported post {$postId}.";
        }
        $destinations = [];
        foreach ($uploads as $file) {
            $destinations[$file['id']] = $file['url'];
        }
        $updated = false;
        $unmapped = 0;
        self::walk($nodes, $bindings, $uploads, $destinations, $updated, $unmapped);
        if ($updated) {
            $record->tree_json_string = wp_json_encode($document);
            $encoded = wp_json_encode($record);
            if (!$record->tree_json_string || !$encoded || !update_post_meta($postId, self::META, wp_slash($encoded))) {
                throw new \RuntimeException("WordPress could not save the localized Breakdance layout on post {$postId}.");
            }
        }
        // Breakdance regenerates these caches on demand using the destination post and media.
        delete_post_meta($postId, '_breakdance_css_file_paths_cache');
        delete_post_meta($postId, '_breakdance_dependency_cache');

        return $unmapped ? "Review {$unmapped} unresolved Breakdance image references on imported post {$postId}." : null;
    }

    private static function walk(array $nodes, array $bindings, array $uploads, array $destinations, bool &$updated, int &$unmapped): void {
        foreach ($nodes as $node) {
            if (($node->data->type ?? '') === 'EssentialElements\\Image') {
                $image = $node->data->properties->content->content->image ?? null;
                if (is_object($image) && ($image->type ?? '') !== 'external_image') {
                    $id = $image->id ?? null;
                    $url = is_string($image->url ?? null) ? $image->url : '';
                    $id = is_int($id) || is_string($id) ? $id : '';
                    // The metadata can already be localized if a prior attempt ended before writing the receipt.
                    if ($url === '' || ($destinations[$id] ?? null) !== $url) {
                        $key = $bindings['ids'][$id] ?? $bindings['urls'][hash('sha256', $url)] ?? null;
                        if ($key && isset($uploads[$key])) {
                            self::localize($image, $uploads[$key]);
                            $updated = true;
                        } else {
                            ++$unmapped;
                        }
                    }
                }
            }
            if (is_array($node->children ?? null)) {
                self::walk($node->children, $bindings, $uploads, $destinations, $updated, $unmapped);
            }
        }
    }

    private static function localize(object $image, array $file): void {
        $id = $file['id'];
        $image->id = $id;
        $image->url = $file['url'];
        if (isset($image->filename)) {
            $image->filename = wp_basename((string) get_attached_file($id));
        }

        $sizes = new \stdClass();
        $names = array_unique(['full', ...array_keys((array) ($image->sizes ?? []))]);
        foreach ($names as $name) {
            $size = wp_get_attachment_image_src($id, (string) $name);
            if ($size && ($name === 'full' || $size[3])) {
                $sizes->{$name} = [
                    'url' => $size[0], 'width' => $size[1], 'height' => $size[2],
                    'attributes' => self::responsive($id, (string) $name),
                ];
            }
        }
        $image->sizes = $sizes;
        $attributes = (array) ($image->attributes ?? []);
        $image->attributes = (object) array_replace($attributes, self::responsive($id, 'full'));
    }

    private static function responsive(int $id, string $size): array {
        return [
            'srcset' => (string) wp_get_attachment_image_srcset($id, $size),
            'sizes' => (string) wp_get_attachment_image_sizes($id, $size),
        ];
    }
}
