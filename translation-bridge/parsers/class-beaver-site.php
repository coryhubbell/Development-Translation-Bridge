<?php
/**
 * Read Beaver Builder layouts and preserve Beaver Themer placement in the site report.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Utils\DEVTB_PHP_Export_Data;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup as Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Archive;
use DEVTB\TranslationBridge\Utils\DEVTB_WXR_Export;

final class DEVTB_Beaver_Site {
	private const THEMER_TYPES = [ 'header', 'footer', 'singular', 'archive', '404', 'part' ];
	private const TEMPLATE_TYPES = [ 'layout', 'row', 'column', 'module' ];
	private const PLACEMENT = [
		'_fl_theme_builder_locations' => 'locations',
		'_fl_theme_builder_exclusions' => 'exclusions',
		'_fl_theme_builder_user_rules' => 'user_rules',
		'_fl_theme_builder_logic' => 'logic',
		'_fl_theme_layout_hook' => 'hook',
		'_fl_theme_layout_order' => 'order',
		'_fl_theme_layout_settings' => 'settings',
	];
	private DEVTB_Beaver_Layout $layouts;

	public function __construct() {
		$this->layouts = new DEVTB_Beaver_Layout();
	}

	/** Recognize site exports while leaving pasted legacy node registries on the page route. */
	public function read( $content, string $filename ): ?array {
		if ( DEVTB_Site_Archive::matches( $content ) ) {
			return DEVTB_Site_Archive::read( $content, 'Beaver', $this->archive(...) );
		}
		if ( is_string( $content ) ) {
			if ( strlen( $content ) > Site::MAX_INPUT ) {
				throw new \InvalidArgumentException( 'The Beaver export exceeds 10 MB.' );
			}
			$content = Site::without_bom( $content );
			if ( DEVTB_WXR_Export::matches( $content ) ) {
				return $this->site( 'wordpress-wxr', $this->wxr( $content, $filename ?: 'beaver-export.xml' ) );
			}
			$serialized = DEVTB_PHP_Export_Data::matches( $content );
			$data = $serialized ? DEVTB_PHP_Export_Data::read( $content ) : json_decode( $content, true, 128 );
		} else {
			$serialized = false;
			$data = $content;
		}
		if ( $filename === '' && ( DEVTB_Beaver_Layout::nodes( $data ) || ! $this->has_template_groups( $data ) ) ) {
			return null;
		}

		$format = $serialized ? 'beaver-template-data' : 'beaver-json';
		$member = $filename ?: ( $serialized ? 'beaver-export.dat' : 'beaver-export.json' );
		return $this->site( $format, $this->templates( $data, $member ) );
	}

	private function has_template_groups( $data ): bool {
		$groups = array_merge( self::THEMER_TYPES, self::TEMPLATE_TYPES );
		return (bool) array_intersect_key( DEVTB_Beaver_Layout::fields( $data ), array_flip( $groups ) );
	}

	private function archive( DEVTB_Site_Archive $archive ): array {
		$names = array_filter( $archive->names(), static fn( $name ) => ! str_starts_with( $name, '__MACOSX/' )
			&& preg_match( '/\.(?:xml|dat|json)$/iD', $name ) );
		if ( ! $names || count( $names ) > Site::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'Expected a Beaver ZIP with between 1 and 150 WXR, DAT or JSON files.' );
		}
		sort( $names, SORT_STRING );
		$pages = [];
		foreach ( $names as $name ) {
			$raw = $archive->text( $name );
			$documents = match ( strtolower( pathinfo( $name, PATHINFO_EXTENSION ) ) ) {
				'xml' => $this->wxr( $raw, $name ),
				'dat' => $this->templates( DEVTB_PHP_Export_Data::read( $raw ), $name ),
				'json' => $this->templates( $archive->json( $name ), $name ),
			};
			array_push( $pages, ...$documents );
			$this->check_count( $pages );
		}
		return $this->site( 'directory', $pages );
	}

	private function templates( $data, string $member ): array {
		$stem = pathinfo( $member, PATHINFO_FILENAME );
		$nodes = DEVTB_Beaver_Layout::nodes( $data );
		if ( $nodes ) {
			$slug = Site::slug( $stem ) ?: 'layout';
			return [ $this->page( $member, $member, $stem, "/$slug/", 'content', $nodes ) ];
		}
		if ( ! $this->has_template_groups( $data ) ) {
			throw new \InvalidArgumentException( 'Expected a Beaver layout registry or template bundle.' );
		}
		$default_type = '';
		foreach ( self::THEMER_TYPES as $type ) {
			if ( $stem === "templates-$type-default" ) {
				$default_type = $type;
				break;
			}
		}
		$pages = [];
		foreach ( DEVTB_Beaver_Layout::fields( $data ) as $group => $records ) {
			if ( ! in_array( $group, [ ...self::THEMER_TYPES, ...self::TEMPLATE_TYPES ], true ) ) {
				continue;
			}
			if ( ! is_array( $records ) && ! $records instanceof \stdClass ) {
				throw new \InvalidArgumentException( 'Invalid Beaver template list.' );
			}
			foreach ( array_values( DEVTB_Beaver_Layout::fields( $records ) ) as $index => $record ) {
				$record = DEVTB_Beaver_Layout::fields( $record );
				$number = $index + 1;
				$title = Site::text( $record['name'] ?? '' ) ?: "$stem $number";
				$slug = Site::slug( Site::text( $record['slug'] ?? '' ) ?: $title ) ?: (string) $number;
				$layout_type = Site::text( $record['layout_type'] ?? '' ) ?: ( $group === 'layout' ? $default_type : $group );
				$placement = in_array( $layout_type, self::THEMER_TYPES, true ) ? [ 'type' => $layout_type ] : null;
				$kind = $placement ? $layout_type : ( $group === 'layout' ? 'template' : $group );
				$pages[] = $this->page( $member, "$member:$group:$number", $title, "/templates/$kind/$slug/", $kind,
					DEVTB_Beaver_Layout::nodes( $record['nodes'] ?? null ), [
						'settings' => DEVTB_Beaver_Layout::fields( $record['settings'] ?? null ), 'placement' => $placement,
						'global' => in_array( $record['global'] ?? null, [ true, 1, '1' ], true ),
					] );
				$this->check_count( $pages );
			}
		}
		return $pages;
	}

	private function wxr( string $xml, string $member ): array {
		$items = DEVTB_WXR_Export::items( $xml, [
			'_fl_builder_enabled', '_fl_builder_data', '_fl_builder_draft', '_fl_builder_data_settings', '_fl_builder_draft_settings',
			'_fl_builder_template_global', '_fl_theme_layout_type', '_wp_attachment_image_alt', ...array_keys( self::PLACEMENT ),
		] );
		$attachments = [];
		foreach ( $items as $item ) {
			if ( $item['type'] === 'attachment' && $item['id'] !== '' ) {
				$attachments[$item['id']] = [ 'url' => Markup::url( $item['attachment'] ), 'alt' => $item['meta']['_wp_attachment_image_alt'] ?? '' ];
			}
		}
		$pages = [];
		foreach ( $items as $index => $item ) {
			$type = $item['type'];
			$meta = $item['meta'];
			$enabled = $meta['_fl_builder_enabled'] ?? '';
			if ( ! in_array( $type, [ 'fl-builder-template', 'fl-theme-layout' ], true ) &&
				( $enabled === '0' || ( ! in_array( $type, [ 'page', 'post' ], true ) && ! in_array( $enabled, [ '1', 'true' ], true ) ) ) ) {
				continue;
			}
			$field = in_array( $meta['_fl_builder_data'] ?? '', [ '', 'a:0:{}' ], true ) ? '_fl_builder_draft' : '_fl_builder_data';
			if ( in_array( $meta[$field] ?? '', [ '', 'a:0:{}' ], true ) ) {
				continue;
			}
			$raw = $meta[$field];
			$data = DEVTB_PHP_Export_Data::matches( $raw ) ? DEVTB_PHP_Export_Data::read( $raw ) : json_decode( $raw, true, 128, JSON_THROW_ON_ERROR );
			$id = $item['id'] ?: (string) ( $index + 1 );
			$title = $item['title'] ?: "Beaver layout $id";
			$slug = Site::slug( $item['slug'] ?: $title ) ?: 'layout-' . Site::slug( $id );
			$url = Markup::url( $item['url'] );
			[ $route, $kind, $placement ] = $this->placement( $item, $slug, $url );
			$pages[] = $this->page( $member, $id, $title, $route, $kind, DEVTB_Beaver_Layout::nodes( $data ), [
				'source_url' => $url, 'attachments' => $attachments, 'placement' => $placement,
				'settings' => DEVTB_Beaver_Layout::fields( $this->meta( $meta[$field . '_settings'] ?? '' ) ),
				'global' => in_array( $meta['_fl_builder_template_global'] ?? '', [ '1', 'true' ], true ),
			] );
			$this->check_count( $pages );
		}
		return $pages;
	}

	private function placement( array $item, string $slug, string $url ): array {
		$type = $item['type'];
		$meta = $item['meta'];
		if ( $type === 'fl-theme-layout' || ! empty( $meta['_fl_theme_layout_type'] ) ) {
			$layout_type = $meta['_fl_theme_layout_type'] ?? '';
			$kind = in_array( $layout_type, self::THEMER_TYPES, true ) ? $layout_type : 'themer';
			$placement = [ 'type' => $layout_type ?: null ];
			foreach ( self::PLACEMENT as $key => $name ) {
				if ( isset( $meta[$key] ) && $meta[$key] !== '' ) {
					$placement[$name] = $this->meta( $meta[$key] );
				}
			}
			return [ "/templates/$kind/$slug/", $kind, $placement ];
		}
		if ( $type === 'fl-builder-template' ) {
			$category = $item['categories']['fl-builder-template-type'][0] ?? 'layout';
			$kind = in_array( $category, [ 'row', 'column', 'module' ], true ) ? $category : 'template';
			return [ "/templates/$kind/$slug/", $kind, null ];
		}
		$path = parse_url( $url, PHP_URL_PATH );
		$query = parse_url( $url, PHP_URL_QUERY ) ?: '';
		$route = $path && ! preg_match( '/(?:^|&)(?:p|page_id)=/', $query ) ? '/' . ltrim( $path, '/' ) : "/$slug/";
		return [ $route, 'content', null ];
	}

	private function meta( string $value ): mixed {
		return DEVTB_PHP_Export_Data::matches( $value ) ? DEVTB_PHP_Export_Data::read( $value ) : $value;
	}

	private function page( string $member, string $id, string $title, string $route, string $kind, array $nodes, array $meta = [] ): array {
		[ $components, $counts, $rebuild ] = $this->layouts->convert( $nodes, $meta['attachments'] ?? [] );
		if ( ! empty( $meta['global'] ) ) {
			$rebuild[] = [ 'type' => 'global-template', 'reason' => 'Recreate the shared template reference.' ];
		}
		$data = [];
		if ( isset( $meta['placement'] ) ) {
			$rebuild[] = [ 'type' => 'themer-placement', 'reason' => 'Assign the template and recreate its placement rules.' ];
			$data['placement'] = $meta['placement'];
		}
		foreach ( [ 'css', 'js' ] as $type ) {
			if ( ! empty( $meta['settings'][$type] ) ) {
				$rebuild[] = [ 'type' => $type, 'reason' => 'Review the source layout’s custom ' . strtoupper( $type ) . '.' ];
			}
		}
		return Site::document( $id, $title, $kind, $member, $route, $data + [
			'components' => $components, 'source_url' => $meta['source_url'] ?? '', 'source_counts' => $counts, 'rebuild' => $rebuild,
		] );
	}

	private function check_count( array $pages ): void {
		if ( count( $pages ) > Site::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'The Beaver export contains more than 150 layouts.' );
		}
	}

	private function site( string $format, array $pages ): array {
		return [ 'source' => [ 'framework' => 'beaver-builder', 'format' => $format, 'version' => null ],
			'pages' => $pages, 'assets' => [], 'dependencies' => [], 'issues' => [
				[ 'type' => 'site-styles', 'reason' => 'Review Beaver theme styling, global design settings, and responsive overrides.' ],
			] ];
	}
}
