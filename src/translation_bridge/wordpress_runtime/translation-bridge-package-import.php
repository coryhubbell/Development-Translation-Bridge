<?php
/**
 * Plugin Name: Translation Bridge Package Import
 * Description: Import one generated migration package with local media and block navigation remapping.
 * Version: 1.0.0
 * Requires at least: 6.7
 * Requires PHP: 8.1
 * License: GPL-2.0-or-later
 */

namespace TranslationBridge\Package;

if (!defined('ABSPATH')) {
    exit;
}

require_once __DIR__ . '/content.php';
require_once __DIR__ . '/breakdance.php';

final class Import {
    private const ACTION = 'devtb-package-import';
    private const MIME = ['.png' => 'image/png', '.jpg' => 'image/jpeg', '.gif' => 'image/gif', '.webp' => 'image/webp'];

    public static function allowed(): bool {
        return current_user_can('import') && current_user_can('upload_files') && current_user_can('edit_theme_options');
    }

    public static function menu(): void {
        add_management_page('Translation Bridge Package Import', 'Translation Bridge Import', 'import', self::ACTION, [self::class, 'display']);
    }

    public static function display(): void {
        if (!self::allowed()) {
            wp_die(esc_html__('You do not have permission to import this migration.'), '', ['response' => 403]);
        }
        echo '<div class="wrap"><h1>Translation Bridge Package Import</h1>';
        if (($_SERVER['REQUEST_METHOD'] ?? '') === 'POST') {
            check_admin_referer(self::ACTION);
            $upload = $_FILES['devtb_wxr'] ?? [];
            try {
                $path = $upload['tmp_name'] ?? '';
                if (($upload['error'] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK || !is_string($path) || !is_uploaded_file($path)) {
                    throw new \RuntimeException('Upload the content.xml file from this migration package.');
                }
                $result = self::run($path);
                echo '<div class="notice notice-success"><p>' . esc_html(sprintf(
                    'Import completed. %d images are available in Media Library. %d navigation references were remapped.',
                    $result['media'], $result['navigation']
                )) . '</p></div>';
                foreach ($result['warnings'] as $warning) {
                    echo '<div class="notice notice-warning"><p>' . esc_html($warning) . '</p></div>';
                }
            } catch (\RuntimeException $error) {
                echo '<div class="notice notice-error"><p>' . esc_html($error->getMessage()) . '</p></div>';
            }
        }
        echo '<p>Activate the matching block theme and install WordPress Importer before importing.</p>';
        echo '<form method="post" enctype="multipart/form-data">';
        wp_nonce_field(self::ACTION);
        echo '<label for="devtb_wxr">Matching content.xml</label> <input required type="file" id="devtb_wxr" name="devtb_wxr" accept=".xml,text/xml,application/xml">';
        submit_button('Import migration package');
        echo '</form></div>';
    }

    public static function run(string $path): array {
        if (!self::allowed()) {
            throw new \RuntimeException('You do not have permission to import this migration.');
        }
        $raw = base64_decode(require __DIR__ . '/manifest.php', true);
        $manifest = json_decode($raw ?: '', true);
        $actual = is_file($path) ? hash_file('sha256', $path) : false;
        if (!$manifest || !$actual || !hash_equals($manifest['wxr'], $actual)) {
            throw new \RuntimeException('This content.xml does not match the installed import helper.');
        }
        if (get_stylesheet() !== $manifest['theme']) {
            throw new \RuntimeException('Activate the block theme from this package first.');
        }
        $package = hash('sha256', $raw);
        $receipt = 'devtb_package_done_' . $package;
        if (is_array($existing = get_option($receipt))) {
            return $existing;
        }
        $lock = 'devtb_package_active_' . $package;
        if (!add_option($lock, time(), '', false)) {
            throw new \RuntimeException('An import of this package is already in progress.');
        }
        try {
            $result = self::apply($path, $manifest, $package);
            update_option($receipt, $result, false);
            return $result;
        } finally {
            delete_option($lock);
        }
    }

    private static function apply(string $path, array $manifest, string $package): array {
        if (!class_exists('\WP_Import')) {
            $directory = WP_PLUGIN_DIR . '/wordpress-importer';
            if (!is_file($directory . '/parsers/class-wxr-parser-xml-processor.php') || !is_file($directory . '/class-wp-import.php')) {
                throw new \RuntimeException('Install WordPress Importer 0.9.7 or later first.');
            }
            require_once ABSPATH . 'wp-admin/includes/import.php';
            require_once ABSPATH . 'wp-admin/includes/class-wp-importer.php';
            require_once $directory . '/compat.php';
            if (!class_exists('WordPress\XML\XMLProcessor')) {
                require_once $directory . '/php-toolkit/load.php';
            }
            foreach (['', '-simplexml', '-xml', '-regex', '-xml-processor'] as $parser) {
                require_once $directory . '/parsers/class-wxr-parser' . $parser . '.php';
            }
            require_once $directory . '/class-wp-import.php';
        }
        if (!method_exists('\WP_Import', 'process_post')) {
            throw new \RuntimeException('Install WordPress Importer 0.9.7 or later first.');
        }
        require_once __DIR__ . '/wxr.php';
        require_once ABSPATH . 'wp-admin/includes/file.php';
        require_once ABSPATH . 'wp-admin/includes/media.php';
        require_once ABSPATH . 'wp-admin/includes/image.php';

        $uploads = [];
        foreach ($manifest['media'] as $key => $file) {
            $uploads[$key] = self::upload($key, $file);
        }
        $known = [];
        $posts = get_posts([
            'post_type' => array_values(get_post_types()), 'post_status' => array_values(get_post_stati()),
            'fields' => 'ids', 'numberposts' => -1, 'meta_key' => '_devtb_package_id', 'meta_value' => $package,
        ]);
        foreach ($posts as $id) {
            $source = (int) get_post_meta($id, '_devtb_package_source_id', true);
            if ($source) {
                $known[$source] = $id;
            }
        }
        foreach ($manifest['attachments'] as $source => $key) {
            $known[$source] = $uploads[$key]['id'];
        }
        $importer = new Wxr($package, $known);
        $stripReceipts = static fn($key) => str_starts_with($key, '_devtb_package_') ? false : $key;
        $createUsers = static fn() => false;
        add_filter('import_post_meta_key', $stripReceipts);
        add_filter('import_allow_create_users', $createUsers);
        ob_start();
        try {
            $importer->import($path, ['rewrite_urls' => true]);
        } finally {
            $notice = ob_get_clean();
            remove_filter('import_post_meta_key', $stripReceipts);
            remove_filter('import_allow_create_users', $createUsers);
        }
        $ids = $importer->processed_posts;
        if (!$ids) {
            throw new \RuntimeException('WordPress Importer did not import any content from the package.');
        }
        $content = new Content($ids, $uploads, $manifest['base']);
        $warnings = [];
        if (str_contains($notice, 'Failed to import')) {
            $warnings[] = 'WordPress Importer reported an item it could not import.';
        }
        foreach ($ids as $source => $id) {
            $post = get_post($id);
            if (!$post || get_post_meta($id, '_devtb_package_id', true) !== $package) {
                continue;
            }
            $breakdance = $manifest['breakdance'][$source] ?? null;
            if ($breakdance !== null && ($warning = BreakdanceMedia::rewrite($id, $breakdance, $uploads))) {
                $warnings[] = $warning;
            }
            self::update($post, $content, $manifest['posts'][$source] ?? [], $package);
        }
        foreach ($manifest['templates'] as $relative => $spec) {
            $warning = self::template($relative, $spec, $content, $package);
            if ($warning) {
                $warnings[] = $warning;
            }
        }
        if ($content->unmapped) {
            $warnings[] = 'Review unmapped source navigation IDs ' . implode(', ', $content->unmapped) . '.';
        }
        return ['media' => count($uploads), 'navigation' => $content->navigation, 'warnings' => $warnings];
    }

    private static function upload(string $key, array $file): array {
        $extension = $file['extension'] ?? '';
        if (!preg_match('/^[0-9a-f]{64}$/D', $key) || !isset(self::MIME[$extension])) {
            throw new \RuntimeException('The package contains invalid media metadata.');
        }
        $existing = get_posts([
            'post_type' => 'attachment', 'post_status' => 'inherit', 'fields' => 'ids', 'numberposts' => -1,
            'meta_key' => '_devtb_package_media_sha256', 'meta_value' => $key,
        ]);
        foreach ($existing as $id) {
            $stored = wp_get_original_image_path($id) ?: get_attached_file($id);
            $url = wp_get_attachment_url($id);
            if ($stored && $url && is_file($stored) && hash_file('sha256', $stored) === $key) {
                return ['id' => $id, 'url' => $url];
            }
        }
        $data = base64_decode(require __DIR__ . '/media/' . $key . '.php', true);
        if ($data === false || hash('sha256', $data) !== $key) {
            throw new \RuntimeException('A bundled image failed its checksum.');
        }
        $name = 'migration-' . substr($key, 0, 16) . $extension;
        $temp = wp_tempnam($name);
        if (!$temp) {
            throw new \RuntimeException('WordPress could not make a temporary media file.');
        }
        try {
            if (file_put_contents($temp, $data) !== strlen($data) || wp_get_image_mime($temp) !== self::MIME[$extension]) {
                throw new \RuntimeException('A bundled image does not match its expected type.');
            }
            $id = media_handle_sideload(['name' => $name, 'tmp_name' => $temp], 0);
            if (is_wp_error($id)) {
                throw new \RuntimeException($id->get_error_message());
            }
            // WordPress can scale large images. Keep the hash identity on the original attachment file.
            update_post_meta($id, '_devtb_package_media_sha256', $key);
            if ($file['alt'] !== '') {
                update_post_meta($id, '_wp_attachment_image_alt', sanitize_text_field($file['alt']));
            }
            return ['id' => $id, 'url' => wp_get_attachment_url($id)];
        } finally {
            if (is_file($temp)) {
                unlink($temp);
            }
        }
    }

    private static function update(\WP_Post $post, Content $content, array $bindings, string $package): void {
        if (get_post_meta($post->ID, '_devtb_package_localized', true) === $package) {
            return;
        }
        $markup = $content->rewrite($post->post_content, $bindings);
        if ($markup !== $post->post_content) {
            $saved = wp_update_post(['ID' => $post->ID, 'post_content' => wp_slash($markup)], true);
            if (is_wp_error($saved)) {
                throw new \RuntimeException($saved->get_error_message());
            }
        }
        update_post_meta($post->ID, '_devtb_package_localized', $package);
    }

    private static function template(string $relative, array $spec, Content $content, string $package): ?string {
        if (!preg_match('~^(templates|parts|block-templates|block-template-parts)/([a-z0-9][a-z0-9_-]*)\.html$~D', $relative, $match)) {
            return 'Review the template filename ' . $relative . '.';
        }
        $root = realpath(get_stylesheet_directory());
        $path = realpath(get_stylesheet_directory() . '/' . $relative);
        if (!$root || !$path || !str_starts_with($path, $root . DIRECTORY_SEPARATOR) || hash_file('sha256', $path) !== $spec['digest']) {
            return 'Review the changed theme template ' . $relative . '.';
        }
        $theme = get_stylesheet();
        $type = in_array($match[1], ['parts', 'block-template-parts'], true) ? 'wp_template_part' : 'wp_template';
        $template = get_block_template($theme . '//' . $match[2], $type);
        $id = $template->wp_id ?? 0;
        if ($id && get_post_meta($id, '_devtb_package_id', true) !== $package) {
            return 'An existing Site Editor customization was kept for ' . $relative . '.';
        }
        if ($id) {
            // A scoped WXR template or a prior partial import already localized this override.
            return null;
        }
        $raw = file_get_contents($path);
        $markup = $content->rewrite($raw, $spec['media']);
        if ($markup === $raw) {
            return null;
        }
        $id = wp_insert_post(wp_slash([
            'post_type' => $type, 'post_status' => 'publish', 'post_name' => $match[2],
            'post_title' => $template->title ?? $match[2], 'post_content' => $markup,
            'meta_input' => ['_devtb_package_id' => $package, '_devtb_package_localized' => $package],
        ]), true);
        if (is_wp_error($id)) {
            throw new \RuntimeException($id->get_error_message());
        }
        wp_set_object_terms($id, $theme, 'wp_theme');
        if ($type === 'wp_template_part' && !empty($template->area)) {
            wp_set_object_terms($id, $template->area, 'wp_template_part_area');
        }
        return null;
    }
}

add_action('admin_menu', [Import::class, 'menu']);
