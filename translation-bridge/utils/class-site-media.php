<?php
/**
 * Localize validated raster bytes in converted site markup.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Utils;

use DEVTB\TranslationBridge\Models\DEVTB_Component;

final class DEVTB_Site_Media {
	private array $images = [];
	private array $inventory = [];
	private int $bytes = 0;

	public function add( string $source, string $bytes ): bool {
		if ( $bytes === '' || strlen( $bytes ) > 2 * 1024 * 1024 ) {
			return false;
		}
		$info = @getimagesizefromstring( $bytes );
		$types = [ 'image/png' => 'png', 'image/jpeg' => 'jpg', 'image/gif' => 'gif', 'image/webp' => 'webp', 'image/avif' => 'avif' ];
		if ( ! isset( $types[$info['mime'] ?? ''] ) || ! $info[0] || ! $info[1] ) {
			return false;
		}
		$mime = $info['mime'];
		$digest = hash( 'sha256', $bytes );
		$path = 'assets/media/' . $digest . '.' . $types[$mime];
		if ( ! isset( $this->inventory[$path] ) ) {
			$this->bytes += strlen( $bytes );
			if ( $this->bytes > 8 * 1024 * 1024 ) {
				throw new \InvalidArgumentException( 'Bundled raster images exceed 8 MB.' );
			}
			$this->inventory[$path] = [ 'path' => $path, 'mime' => $mime, 'sha256' => $digest, 'bytes' => strlen( $bytes ), 'source' => $source ];
		}
		$this->images[$source] = "data:$mime;base64," . base64_encode( $bytes );
		return true;
	}

	public function assets(): array {
		return array_values( $this->inventory );
	}

	/** Keep the site route's rich text and media safe to preview. */
	public function apply( DEVTB_Component $component, string $base = '' ): void {
		$component->content = DEVTB_Portable_Markup::clean( $component->content );
		$component->styles = [];
		foreach ( [ 'url', 'href', 'image_url', 'src', 'video_url' ] as $key ) {
			if ( ! array_key_exists( $key, $component->attributes ) ) {
				continue;
			}
			$raw = $component->attributes[$key];
			$url = DEVTB_Portable_Markup::url( $raw );
			if ( in_array( $key, [ 'image_url', 'src' ], true ) && $component->type === 'image' ) {
				$embedded = $this->localized( $raw, $base );
				if ( $embedded !== '' ) {
					$url = $embedded;
					$component->attributes['_site_raster_media'] = true;
				}
			}
			$component->attributes[$key] = $url;
		}
		// Keep linked image widgets editable as images when the source is a lone rich-text img.
		if ( $component->type === 'text' && preg_match( '~^\s*(?:<p>\s*)?<img\s+([^<>]+?)\s*/?>\s*(?:</p>)?\s*$~iD', $component->content, $image ) &&
			preg_match( '~\bsrc=(["\'])(.*?)\1~i', $image[1], $src ) && ( $embedded = $this->localized( $src[2], $base ) ) !== '' ) {
			preg_match( '~\balt=(["\'])(.*?)\1~i', $image[1], $alt );
			$component->type = 'image';
			$component->content = '';
			$component->attributes['image_url'] = $embedded;
			$component->attributes['alt_text'] = html_entity_decode( $alt[2] ?? '', ENT_QUOTES | ENT_HTML5, 'UTF-8' );
			$component->attributes['_site_raster_media'] = true;
		}
		foreach ( $component->children as $child ) {
			$this->apply( $child, $base );
		}
	}

	public function localized( $raw, string $base = '' ): string {
		if ( ! is_string( $raw ) ) {
			return '';
		}
		$url = DEVTB_Portable_Markup::url( $raw );
		$origin = parse_url( $url, PHP_URL_HOST );
		$path = ltrim( parse_url( $url, PHP_URL_PATH ) ?: '', '/' );
		return $this->images[$raw] ?? ( ! $origin || $origin === parse_url( $base, PHP_URL_HOST ) ? ( $this->images[$path] ?? '' ) : '' );
	}
}
