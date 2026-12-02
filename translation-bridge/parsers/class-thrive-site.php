<?php
/**
 * Read native Thrive Architect content, landing pages, and media.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Utils\DEVTB_PHP_Export_Data;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup as Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Archive;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Media;
use DEVTB\TranslationBridge\Utils\DEVTB_WXR_Export;

final class DEVTB_Thrive_Site {
	private const THRIVE_MARKUP = '~["\s](?:thrv_|tve_|tcb-flex-|tcb-button-)~i';
	private const IMAGE_ID = '/^[a-f0-9]{32}$/iD';
	private const IMAGE_TOKEN = '/\{\{img=([a-f0-9]{32})\}\}/i';
	private const META = [ 'tve_updated_post', 'tve_landing_page', 'tve_custom_css', 'tve_user_custom_css' ];

	public function read( $content, string $filename ): ?array {
		if ( DEVTB_Site_Archive::matches( $content ) ) {
			return DEVTB_Site_Archive::read( $content, 'Thrive', fn( DEVTB_Site_Archive $archive ) => $this->package( $archive, $filename ) );
		}
		if ( ! is_string( $content ) ) {
			return null;
		}
		$content = Site::without_bom( $content );
		$wxr = DEVTB_WXR_Export::matches( $content );
		if ( ! $wxr && ! preg_match( '/\.html?$/iD', $filename ) ) {
			return null;
		}
		if ( strlen( $content ) > Site::MAX_INPUT ) {
			throw new \InvalidArgumentException( 'The Thrive export exceeds 10 MB.' );
		}
		if ( $wxr ) {
			return $this->site( 'wordpress-wxr', $this->wxr( $content, $filename ?: 'thrive-export.xml' ) );
		}
		$title = pathinfo( $filename, PATHINFO_FILENAME );
		return $this->site( 'thrive-html', [ $this->page( $content, $filename, $filename, $title, 'content', '/' ) ] );
	}

	private function package( DEVTB_Site_Archive $archive, string $filename ): array {
		$names = $archive->names();
		$config_names = array_values( array_filter( $names, static fn( $name ) => ! str_starts_with( $name, '__MACOSX/' )
			&& in_array( basename( $name ), [ 'lp.json', 'tve_content.json' ], true ) ) );
		if ( count( $config_names ) !== 1 ) {
			throw new \InvalidArgumentException( 'Expected one Thrive landing-page or content export in the ZIP.' );
		}
		$config_name = $config_names[0];
		$prefix = dirname( $config_name ) === '.' ? '' : dirname( $config_name ) . '/';
		$landing = basename( $config_name ) === 'lp.json';
		$kind = $landing ? 'landing-page' : 'content';
		$html_name = $prefix . ( $landing ? 'lp.html' : 'tve_content.html' );
		$config = $archive->json( $config_name );
		$content = $archive->text( $html_name );
		$sections = Site::object( $config['sections'] ?? null );
		$header = $this->section( $sections['header'] ?? null );
		$footer = $this->section( $sections['footer'] ?? null );
		if ( $header !== '' ) {
			$content = "<header>$header</header>\n" . $content;
		}
		if ( $footer !== '' ) {
			$content .= "\n<footer>$footer</footer>";
		}

		$media = new DEVTB_Site_Media();
		$images = [];
		foreach ( Site::object( $config['image_map'] ?? null ) as $id => $_image ) {
			if ( ! preg_match( self::IMAGE_ID, (string) $id ) ) {
				continue;
			}
			$path = $prefix . 'images/' . $id . '.img_file';
			$bytes = $archive->bytes( $path, 2 * 1024 * 1024 );
			if ( $bytes !== null && $media->add( $path, $bytes ) ) {
				$images[strtolower( $id )] = $path;
			}
		}

		$filename = $filename ?: 'thrive-export.zip';
		$title = Site::text( $config['post_title'] ?? '' ) ?: pathinfo( $filename, PATHINFO_FILENAME );
		$css = ! empty( $config['tve_custom_css'] ) || ! empty( $config['tve_user_custom_css'] ) || ! empty( $config['tve_globals'] );
		$placement = $landing ? [ 'type' => $kind, 'template' => Site::text( $config['tve_landing_page'] ?? '' ) ?: null ] : null;
		$pages = [ $this->page( $content, "$filename/$html_name", $filename, $title, $kind, '/', '', $placement, $css, $media, $images ) ];
		$lightboxes = Site::object( $config['lightbox'] ?? null );
		sort( $names, SORT_STRING );
		foreach ( $names as $name ) {
			if ( dirname( $name ) !== $prefix . 'lightboxes' || ! preg_match( '/\.html$/iD', $name ) ) {
				continue;
			}
			$id = pathinfo( $name, PATHINFO_FILENAME );
			$settings = Site::object( $lightboxes[$id] ?? null );
			$title = Site::text( $settings['post_title'] ?? '' ) ?: "Lightbox $id";
			$slug = Site::slug( pathinfo( $filename, PATHINFO_FILENAME ) . '-' . $id );
			$pages[] = $this->page( $archive->text( $name ), "$filename/$name", "$filename:$name", $title, 'lightbox', "/templates/lightbox/$slug/",
				'', [ 'type' => 'lightbox', 'original_id' => $id ], false, $media, $images );
			$this->check_count( $pages );
		}
		$version = Site::text( $config['tve_version'] ?? '' );
		return $this->site( "thrive-$kind-archive", $pages, $media->assets(), $version );
	}

	private function section( $entry ): string {
		$entry = Site::object( $entry );
		$fields = Site::object( $entry['meta_input'] ?? $entry );
		return Site::text( $fields['tve_updated_post'] ?? '' ) ?: Site::text( $fields['content'] ?? '' );
	}

	private function wxr( string $xml, string $member ): array {
		$items = DEVTB_WXR_Export::items( $xml, self::META );
		$pages = [];
		foreach ( $items as $index => $item ) {
			if ( in_array( $item['type'], [ 'attachment', 'revision', 'nav_menu_item' ], true ) ) {
				continue;
			}
			$meta = $item['meta'];
			$content = $meta['tve_updated_post'] ?? '';
			if ( preg_match( '/^s:\d+:"/', $content ) ) {
				$content = DEVTB_PHP_Export_Data::read( $content );
			}
			if ( ! is_string( $content ) || trim( $content ) === '' ) {
				if ( ! preg_match( self::THRIVE_MARKUP, $item['content'] ) ) {
					continue;
				}
				$content = $item['content'];
			}
			$id = $item['id'] ?: (string) ( $index + 1 );
			$title = $item['title'] ?: "Thrive page $id";
			$slug = Site::slug( $item['slug'] ?: $title ) ?: 'thrive-' . Site::slug( $id );
			$url = Markup::url( $item['url'] );
			$path = parse_url( $url, PHP_URL_PATH );
			$route = $path && ! preg_match( '/(?:^|&)(?:p|page_id)=/', parse_url( $url, PHP_URL_QUERY ) ?: '' ) ? $path : "/$slug/";
			$template = $meta['tve_landing_page'] ?? '';
			$kind = $template !== '' ? 'landing-page' : 'content';
			$placement = $template !== '' ? [ 'type' => $kind, 'template' => $template ] : null;
			if ( in_array( $item['type'], [ 'tcb_lightbox', 'tcb_symbol' ], true ) ) {
				$kind = $item['type'] === 'tcb_lightbox' ? 'lightbox' : 'symbol';
				$placement = [ 'type' => $kind ];
				$route = "/templates/$kind/$slug/";
			}
			$pages[] = $this->page( $content, $member, $id, $title, $kind, $route, $url, $placement,
				! empty( $meta['tve_custom_css'] ) || ! empty( $meta['tve_user_custom_css'] ) );
			$this->check_count( $pages );
		}
		return $pages;
	}

	private function page( string $content, string $member, string $id, string $title, string $kind, string $route, string $url = '',
		?array $placement = null, bool $css = false, ?DEVTB_Site_Media $media = null, array $images = [] ): array {
		$counts = Site::inventory( $content );
		$links = count( array_filter( $counts['links'], [ Markup::class, 'url' ] ) );
		preg_match_all( self::IMAGE_TOKEN, $content, $matches );
		$missing = array_values( array_diff( array_unique( array_map( 'strtolower', $matches[1] ) ), array_keys( $images ) ) );
		$content = preg_replace_callback( self::IMAGE_TOKEN, static fn( $match ) => $images[strtolower( $match[1] )] ?? '', $content );
		[ $components, $rebuild ] = ( new DEVTB_Thrive_Layout( $media ) )->convert( $content );
		if ( $links < $counts['counts']['links'] ) {
			$rebuild[] = [ 'type' => 'element-event', 'count' => $counts['counts']['links'] - $links, 'reason' => 'Recreate nonportable link actions.' ];
		}
		if ( $missing ) {
			$rebuild[] = [ 'type' => 'archive-image', 'ids' => $missing, 'reason' => 'Resolve these images from the original Thrive export.' ];
		}
		if ( $css ) {
			$rebuild[] = [ 'type' => 'css', 'reason' => 'Review the exported Thrive CSS on the destination.' ];
		}
		if ( $placement && $kind !== 'landing-page' ) {
			$rebuild[] = [ 'type' => 'layout-placement', 'reason' => 'Reconnect the Thrive layout or trigger.' ];
		}
		$counts['counts']['links'] = $links;
		$metadata = [ 'components' => $components, 'source_url' => $url, 'source_counts' => $counts['counts'], 'rebuild' => $rebuild ];
		if ( $placement ) {
			$metadata['placement'] = $placement;
		}
		return Site::document( $id, $title, $kind, $member, $route, $metadata );
	}

	private function check_count( array $pages ): void {
		if ( count( $pages ) > Site::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'The Thrive export contains more than 150 documents.' );
		}
	}

	private function site( string $format, array $pages, array $assets = [], string $version = '' ): array {
		return [ 'source' => [ 'framework' => 'thrive', 'format' => $format, 'version' => $version ?: null ],
			'pages' => $pages, 'assets' => $assets, 'dependencies' => [], 'issues' => [
				[ 'type' => 'theme-styles', 'reason' => 'Review Thrive styles, responsive overrides, and integrations.' ],
			] ];
	}
}
