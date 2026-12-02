<?php

namespace TranslationBridge\Package;

if (!defined('ABSPATH')) {
    exit;
}

/** Scope native import behavior to the selected package instance. */
final class Wxr extends \WP_Import {
    public function __construct(private string $package, private array $known) {}

    public function process_posts() {
        $this->processed_posts = $this->known;
        $this->posts = array_filter($this->posts, static fn($post) => $post['post_type'] !== 'attachment');
        // Reuse only IDs recorded for this package. The official importer's title/date lookup can match unrelated content.
        $forceNew = static fn() => 0;
        $mark = function ($id, $source) {
            if (!is_wp_error($id) && $id && $source) {
                update_post_meta($id, '_devtb_package_source_id', (int) $source);
                update_post_meta($id, '_devtb_package_id', $this->package);
            }
        };
        add_filter('wp_import_existing_post', $forceNew, PHP_INT_MAX);
        add_action('wp_import_insert_post', $mark, 10, 2);
        try {
            parent::process_posts();
        } finally {
            remove_filter('wp_import_existing_post', $forceNew, PHP_INT_MAX);
            remove_action('wp_import_insert_post', $mark, 10);
        }
    }
}
