<?php

namespace TranslationBridge\Package;

if (!defined('ABSPATH')) {
    exit;
}

final class Content {
    public int $navigation = 0;
    public array $unmapped = [];

    public function __construct(private array $ids, private array $uploads, private string $base) {}

    public function rewrite(string $markup, array $bindings): string {
        if ($markup === '') {
            return $markup;
        }
        $blocks = parse_blocks($markup);
        $updated = $this->blocks($blocks, $bindings);
        return $blocks === $updated ? $markup : serialize_blocks($updated);
    }

    private function file(string $value, array $bindings): ?array {
        $key = $bindings[hash('sha256', $value)] ?? null;
        if (!$key && $this->base !== '') {
            foreach ([home_url(), site_url()] as $destination) {
                $destination = rtrim($destination, '/');
                if (str_starts_with($value, $destination . '/')) {
                    $source = rtrim($this->base, '/') . substr($value, strlen($destination));
                    $key = $bindings[hash('sha256', $source)] ?? null;
                    if ($key) {
                        break;
                    }
                }
            }
        }
        return $key ? ($this->uploads[$key] ?? null) : null;
    }

    private function blocks(array $blocks, array $bindings): array {
        foreach ($blocks as &$block) {
            $name = $block['blockName'];
            $attrs = $block['attrs'];
            if ($name === 'core/navigation' && !empty($attrs['ref'])) {
                $old = (int) $attrs['ref'];
                $id = $this->ids[$old] ?? 0;
                if ($id && get_post_type($id) === 'wp_navigation') {
                    $attrs['ref'] = $id;
                    $this->navigation += (int) ($id !== $old);
                } else {
                    $this->unmapped[$old] = $old;
                    unset($attrs['ref']);
                    if (!$block['innerBlocks']) {
                        $block['innerBlocks'] = parse_blocks('<!-- wp:page-list /-->');
                        $block['innerContent'] = [null];
                    }
                }
            } elseif (in_array($name, ['core/navigation-link', 'core/navigation-submenu'], true)
                && ($attrs['kind'] ?? '') === 'post-type' && !empty($attrs['id'])) {
                $old = (int) $attrs['id'];
                $id = $this->ids[$old] ?? 0;
                if ($id && get_post_type($id) === ($attrs['type'] ?? '')) {
                    $attrs['id'] = $id;
                    $attrs['url'] = get_permalink($id);
                    $this->navigation += (int) ($id !== $old);
                } else {
                    $this->unmapped[$old] = $old;
                    unset($attrs['id']);
                    $attrs['kind'] = 'custom';
                    $attrs['type'] = 'custom';
                }
            }

            $imageId = null;
            if (in_array($name, ['core/image', 'core/cover', 'core/media-text'], true)) {
                $urlAttr = $name === 'core/media-text' ? 'mediaUrl' : 'url';
                $idAttr = $name === 'core/media-text' ? 'mediaId' : 'id';
                $file = isset($attrs[$urlAttr]) && is_string($attrs[$urlAttr]) ? $this->file($attrs[$urlAttr], $bindings) : null;
                if (!$file && $name === 'core/image') {
                    foreach ($block['innerContent'] as $chunk) {
                        if (is_string($chunk)) {
                            $tag = new \WP_HTML_Tag_Processor($chunk);
                            if ($tag->next_tag('img') && is_string($src = $tag->get_attribute('src'))) {
                                $file = $this->file($src, $bindings);
                                if ($file) {
                                    break;
                                }
                            }
                        }
                    }
                }
                if ($file) {
                    $imageId = $attrs[$idAttr] = $file['id'];
                    if ($name !== 'core/image' || isset($attrs[$urlAttr])) {
                        $attrs[$urlAttr] = $file['url'];
                    }
                } elseif (!empty($attrs[$idAttr])) {
                    $old = (int) $attrs[$idAttr];
                    $id = $this->ids[$old] ?? 0;
                    if ($id && get_post_type($id) === 'attachment') {
                        $imageId = $attrs[$idAttr] = $id;
                    } else {
                        unset($attrs[$idAttr]);
                        $imageId = 0;
                    }
                }
            }
            $block['attrs'] = $attrs;
            $block['innerBlocks'] = $this->blocks($block['innerBlocks'], $bindings);
            foreach ($block['innerContent'] as &$chunk) {
                if (is_string($chunk)) {
                    $chunk = $this->html($chunk, $bindings, $imageId);
                }
            }
            unset($chunk);
        }
        unset($block);
        return $blocks;
    }

    private function html(string $markup, array $bindings, ?int $imageId): string {
        if (!$bindings && $imageId === null) {
            return $markup;
        }
        $tags = new \WP_HTML_Tag_Processor($markup);
        while ($tags->next_tag()) {
            $tag = $tags->get_tag();
            $src = null;
            if (in_array($tag, ['IMG', 'SOURCE', 'VIDEO', 'A'], true)) {
                $attr = match ($tag) {
                    'A' => 'href', 'VIDEO' => 'poster', default => 'src',
                };
                $src = $tags->get_attribute($attr);
                if (is_string($src) && ($file = $this->file($src, $bindings))) {
                    $tags->set_attribute($attr, $file['url']);
                }
                if (is_string($srcset = $tags->get_attribute('srcset'))) {
                    $result = preg_replace_callback('~(data:[^\s]+|[^\s,]+)(\s+\d+(?:\.\d+)?[whx])?~i', function ($match) use ($bindings) {
                        $url = rtrim($match[1], ',');
                        $file = $this->file($url, $bindings);
                        return $file ? $file['url'] . substr($match[1], strlen($url)) . ($match[2] ?? '') : $match[0];
                    }, $srcset);
                    if ($result !== $srcset) {
                        $tags->set_attribute('srcset', $result);
                    }
                }
            }
            if ($tag === 'IMG' && $imageId !== null) {
                $classes = preg_split('/\s+/', (string) $tags->get_attribute('class'), -1, PREG_SPLIT_NO_EMPTY);
                foreach ($classes as $class) {
                    if (preg_match('/^wp-image-\d+$/D', $class)) {
                        $tags->remove_class($class);
                    }
                }
                if ($imageId > 0) {
                    $tags->add_class('wp-image-' . $imageId);
                }
            }
            if (is_string($style = $tags->get_attribute('style'))) {
                $styles = preg_replace_callback('~url\(\s*(?:"([^"]*)"|\'([^\']*)\'|([^)]*))\s*\)~i', function ($match) use ($bindings) {
                    $url = trim(($match[1] ?? '') ?: (($match[2] ?? '') ?: ($match[3] ?? '')));
                    $file = $this->file($url, $bindings);
                    return $file ? 'url("' . esc_url_raw($file['url']) . '")' : $match[0];
                }, $style);
                if ($styles !== $style) {
                    $tags->set_attribute('style', $styles);
                }
            }
        }
        return $tags->get_updated_html();
    }
}
