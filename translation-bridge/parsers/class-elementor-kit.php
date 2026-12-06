<?php
/**
 * Read an Elementor Website Template ZIP in the PHP runtime.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Media;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Archive;

final class DEVTB_Elementor_Kit {
	private const REBUILD = [
		'e-component' => 'Resolve the reusable Atomic component and its overrides.',
		'e-form' => 'Rebuild form submission and integrations.',
		'form' => 'Rebuild form submission and integrations.',
		'loop-grid' => 'Recreate the Elementor query and loop template.',
		'loop-carousel' => 'Recreate the Elementor query and loop template.',
		'shortcode' => 'Reconnect the WordPress shortcode provider.',
	];

	public function read( string $content ): array {
		return DEVTB_Site_Archive::read( $content, 'Elementor', $this->parse(...) );
	}

	private function parse( DEVTB_Site_Archive $archive ): array {
		$manifest = $archive->json( 'manifest.json' );
		$version = Site::text( $manifest['elementor_version'] ?? '' );
		if ( $version === '' ) {
			throw new \InvalidArgumentException( 'Expected an Elementor Website Template manifest.' );
		}
		$classes = $this->definitions( $archive, 'global-classes' );
		$legacy = $archive->json( 'global-classes.json' );
		if ( ! $classes && $legacy ) {
			foreach ( Site::object( $legacy['items'] ?? null ) as $id => $entry ) {
				if ( self::identifier( (string) $id ) && is_array( $entry ) ) {
					$classes[$id] = $entry;
				}
			}
		}
		$order = $archive->json( 'global-classes/order.json' ) ?: Site::object( $legacy['order'] ?? null );
		$ordered = [];
		foreach ( $order as $item ) {
			$id = is_array( $item ) ? Site::text( $item['id'] ?? '' ) : Site::text( $item );
			if ( isset( $classes[$id] ) ) {
				$ordered[$id] = $classes[$id];
			}
		}
		$settings = $archive->json( 'site-settings.json' );
		$settings = Site::object( $settings['settings'] ?? null );
		$variables = $archive->json( 'global-variables.json' );
		$styles = new DEVTB_Elementor_Kit_Styles( Site::object( $variables['data'] ?? null ), $ordered + $classes,
			$this->definitions( $archive, 'default-styles' ), $settings );
		$media = new DEVTB_Site_Media();
		$issues = $styles->issues;
		foreach ( $archive->names() as $name ) {
			if ( preg_match( '~^wp-content/uploads/.+\.(?:png|jpe?g|gif|webp|avif)$~iD', $name ) ) {
				$bytes = $archive->bytes( $name, 2 * 1024 * 1024 );
				if ( ! is_string( $bytes ) || ! $media->add( $name, $bytes ) ) {
					$issues[] = [ 'type' => 'elementor-media', 'source' => $name, 'reason' => 'Review the unsupported or oversized bundled image.' ];
				}
			}
		}
		$content = Site::object( $manifest['content'] ?? null );
		$templates = Site::object( $manifest['templates'] ?? null );
		if ( count( $templates ) + count( Site::object( $content['page'] ?? null ) ) + count( Site::object( $content['post'] ?? null ) ) > Site::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'The Elementor ZIP contains more than 150 pages and templates.' );
		}
		$home = rtrim( DEVTB_Portable_Markup::url( $manifest['site'] ?? '' ), '/' );
		$pages = [];
		foreach ( [ 'page' => Site::object( $content['page'] ?? null ), 'post' => Site::object( $content['post'] ?? null ), 'template' => $templates ] as $type => $entries ) {
			foreach ( $entries as $id => $meta ) {
				$meta = Site::object( $meta );
				$member = $type === 'template' ? "templates/$id.json" : "content/$type/$id.json";
				if ( ! self::identifier( (string) $id ) || ! $archive->has( $member ) ) {
					throw new \InvalidArgumentException( 'The Elementor manifest references a missing or invalid document.' );
				}
				$data = $archive->json( $member );
				if ( ! is_array( $data['content'] ?? null ) || ! array_is_list( $data['content'] ) ) {
					throw new \InvalidArgumentException( 'Expected an Elementor content list in a kit document.' );
				}
				$page = $this->document( (string) $id, $type, $member, $data, $meta, $home, $styles, $media );
				if ( $page['components'] ) {
					$pages[] = $page;
				} else {
					$issues[] = [ 'type' => 'elementor-empty-content', 'member' => $member, 'reason' => 'Review the empty source document.' ];
				}
			}
		}
		foreach ( $content as $type => $items ) {
			if ( $items && ! in_array( $type, [ 'page', 'post' ], true ) ) {
				$issues[] = [ 'type' => 'elementor-custom-content', 'post_type' => $type, 'reason' => 'Review this Elementor post type separately.' ];
			}
		}
		if ( array_filter( Site::object( $manifest['wp-content'] ?? null ) ) ) {
			$issues[] = [ 'type' => 'elementor-wordpress-content', 'reason' => 'Review the separate WordPress content exports in the kit.' ];
		}
		if ( ! empty( $settings['custom_css'] ) ) {
			$issues[] = [ 'type' => 'elementor-custom-css', 'reason' => 'Review source site CSS and rebuild any destination rules.' ];
		}
		return [ 'source' => [ 'framework' => 'elementor', 'format' => 'website-template', 'version' => $version ],
			'pages' => $pages, 'dependencies' => $styles->dependencies, 'issues' => $issues, 'assets' => $media->assets() ];
	}

	private function definitions( DEVTB_Site_Archive $archive, string $directory ): array {
		$records = [];
		$names = $archive->names();
		sort( $names, SORT_STRING );
		foreach ( $names as $name ) {
			if ( ! preg_match( '~^' . $directory . '/([a-zA-Z0-9_-]+)\.json$~D', $name, $match ) || $match[1] === 'order' ) {
				continue;
			}
			$definition = $archive->json( $name );
			if ( ( $definition['id'] ?? null ) !== $match[1] ) {
				throw new \InvalidArgumentException( 'Invalid Elementor style identifier.' );
			}
			$records[$match[1]] = $definition;
		}
		return $records;
	}

	private function document( string $id, string $type, string $member, array $data, array $meta, string $home,
		DEVTB_Elementor_Kit_Styles $styles, DEVTB_Site_Media $media ): array {
		$components = ( new DEVTB_Elementor_Parser() )->parse( $data );
		$title = Site::text( $meta['title'] ?? $data['title'] ?? '' ) ?: $id;
		$url = DEVTB_Portable_Markup::url( $meta['url'] ?? '' );
		$route = parse_url( $url, PHP_URL_PATH ) ?: '/' . ( Site::slug( $title ) ?: $id ) . '/';
		$metadata = [ 'source_url' => $url, 'components' => $components ];
		[ $counts, $rebuild ] = $this->inventory( $data['content'] );
		if ( $type === 'template' ) {
			$part = Site::text( $meta['doc_type'] ?? $meta['type'] ?? '' );
			$type = in_array( $part, [ 'header', 'footer' ], true ) ? $part : 'template';
			$route = '/templates/' . ( Site::slug( $title ) ?: 'layout' ) . "-$id/";
			$metadata['placement'] = [ 'conditions' => Site::object( $meta['conditions'] ?? null ), 'status' => 'review' ];
			$rebuild[] = [ 'type' => 'elementor-template', 'reason' => 'Review Elementor template placement on the destination.' ];
		} elseif ( ctype_digit( $id ) ) {
			$selector = $type === 'page' ? 'page_id' : 'p';
			$query = '?' . $selector . '=' . $id;
			$path = ( rtrim( parse_url( $home, PHP_URL_PATH ) ?: '', '/' ) ?: '' ) . '/';
			$metadata['aliases'] = [ $path . $query, $home . '/' . $query ];
			parse_str( parse_url( $url, PHP_URL_QUERY ) ?: '', $params );
			if ( ! empty( $meta['show_on_front'] ) || ( $home !== '' && $url === $home . '/' ) ) {
				$route = '/';
			} elseif ( array_intersect_key( $params, array_flip( [ 'p', 'page_id' ] ) ) === [ $selector => $id ] ) {
				// Plain permalinks share a path, and distinct posts can share a title.
				$route = '/' . ( Site::slug( $title ) ?: $type ) . "-$id/";
			}
		}
		[ $css, $queries, $style_review ] = $styles->apply( $data['content'], $components, substr( sha1( $member ), 0, 8 ) );
		foreach ( $components as $component ) {
			$media->apply( $component, $home );
		}
		return Site::document( $id, $title, $type, $member, $route, $metadata + [
			'source_counts' => $counts, 'rebuild' => array_merge( $rebuild, $style_review ), 'css' => $css, 'media_queries' => $queries,
		] );
	}

	private static function identifier( string $id ): bool {
		return (bool) preg_match( '/^[a-zA-Z0-9_-]+$/D', $id );
	}

	private function inventory( array $nodes ): array {
		$counts = array_fill_keys( [ 'headings', 'links', 'images', 'legacy_elements', 'atomic_elements' ], 0 );
		$rebuild = [];
		foreach ( $nodes as $node ) {
			if ( ! is_array( $node ) ) {
				continue;
			}
			$atomic = DEVTB_Elementor4_Parser::atomic_element_type( $node );
			$kind = $atomic ?? Site::text( $node['widgetType'] ?? $node['elType'] ?? '' );
			++$counts[$atomic ? 'atomic_elements' : 'legacy_elements'];
			$settings = Site::object( $node['settings'] ?? null );
			$unwrap = [ DEVTB_Elementor_Kit_Styles::class, 'unwrap' ];
			$image = Site::object( $unwrap( $settings['image'] ?? null ) );
			$link = Site::object( $unwrap( $settings['link'] ?? null ) );
			$counts['headings'] += (int) in_array( $kind, [ 'heading', 'e-heading' ], true );
			$counts['images'] += (int) ( in_array( $kind, [ 'image', 'e-image' ], true ) && ! empty( $image['url'] ?? $image['src']['url'] ?? '' ) );
			$counts['links'] += (int) ! empty( $link['destination'] ?? $link['url'] ?? '' );
			foreach ( [ 'editor', 'paragraph', 'html' ] as $field ) {
				$text = Site::text( $unwrap( $settings[$field] ?? null ) );
				foreach ( Site::inventory( $text )['counts'] as $key => $count ) {
					$counts[$key] += $count;
				}
			}
			$id = Site::text( $node['id'] ?? '' );
			if ( isset( self::REBUILD[$kind] ) ) {
				$rebuild[] = [ 'type' => $kind, 'element' => $id, 'reason' => self::REBUILD[$kind] ];
			}
			if ( ! empty( $settings['__globals__'] ) || ! empty( $settings['__dynamic__'] ) ) {
				$rebuild[] = [ 'type' => 'elementor-settings', 'element' => $id, 'reason' => 'Review legacy global styles or dynamic fields.' ];
			}
			[ $child_counts, $child_rebuild ] = $this->inventory( Site::object( $node['elements'] ?? null ) );
			foreach ( $child_counts as $key => $count ) {
				$counts[$key] += $count;
			}
			array_push( $rebuild, ...$child_rebuild );
		}
		return [ $counts, $rebuild ];
	}
}
