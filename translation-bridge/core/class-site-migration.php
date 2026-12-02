<?php
/**
 * Render builder site exports with the existing PHP conversion engine.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Core;

use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Parsers\DEVTB_Avada_Site;
use DEVTB\TranslationBridge\Parsers\DEVTB_Beaver_Site;
use DEVTB\TranslationBridge\Parsers\DEVTB_Bricks_Site;
use DEVTB\TranslationBridge\Parsers\DEVTB_Divi_Theme_Site;
use DEVTB\TranslationBridge\Parsers\DEVTB_Elementor_Kit;
use DEVTB\TranslationBridge\Parsers\DEVTB_Kadence_Site;
use DEVTB\TranslationBridge\Parsers\DEVTB_Thrive_Site;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Archive;

final class DEVTB_Site_Migration {
	const ZIP_PREFIX = 'data:application/zip;base64,';
	const MAX_INPUT = 10 * 1024 * 1024;
	const MAX_DOCUMENTS = 150;

	public static function read( $content, string $framework, array $options ): ?array {
		$framework = strtolower( trim( $framework ) );
		if ( $framework === 'avada' ) {
			return ( new DEVTB_Avada_Site() )->read( $content, self::source_filename( $options ) );
		}
		if ( $framework === 'thrive' ) {
			return ( new DEVTB_Thrive_Site() )->read( $content, self::source_filename( $options, true ) );
		}
		if ( in_array( $framework, [ 'beaver-builder', 'beaverbuilder', 'beaver' ], true ) ) {
			return ( new DEVTB_Beaver_Site() )->read( $content, self::source_filename( $options ) );
		}
		if ( in_array( $framework, [ 'bricks', 'kadence', 'kadenceblocks', 'kadence-blocks' ], true ) ) {
			return self::read_bricks_or_kadence( $content, $framework, self::source_filename( $options ) );
		}
		if ( in_array( $framework, [ 'elementor', 'elementor-4', 'elementor4', 'elementor-atomic' ], true )
			&& DEVTB_Site_Archive::matches( $content ) ) {
			return ( new DEVTB_Elementor_Kit() )->read( $content );
		}
		if ( ! in_array( $framework, [ 'divi', 'divi-5', 'divi5' ], true ) ) {
			return null;
		}
		$export = self::object( is_string( $content ) ? json_decode( self::without_bom( $content ), true, 128 ) : $content );
		if ( ( $export['context'] ?? '' ) !== 'et_theme_builder' ) {
			return null;
		}
		if ( is_string( $content ) && strlen( $content ) > self::MAX_INPUT ) {
			throw new \InvalidArgumentException( 'The Divi Theme Builder export exceeds 10 MB.' );
		}
		$companion = $options['divi_components'] ?? '';
		$components = [];
		if ( $companion !== '' ) {
			if ( ! is_string( $companion ) || strlen( $companion ) > self::MAX_INPUT ) {
				throw new \InvalidArgumentException( 'The Divi Component Manager export exceeds 10 MB or is not JSON text.' );
			}
			$components = json_decode( self::without_bom( $companion ), true, 128, JSON_THROW_ON_ERROR );
			if ( ! is_array( $components ) || ! ( self::object( $components['components'] ?? null ) ?: self::object( $components['data'] ?? null ) ) ) {
				throw new \InvalidArgumentException( 'The Divi Component Manager export has no component records.' );
			}
		}
		return ( new DEVTB_Divi_Theme_Site() )->read( $export, $components );
	}

	private static function source_filename( array $options, bool $zip_name = false ): string {
		$filename = self::text( $options['site_filename'] ?? '' );
		$extensions = $zip_name ? 'htm|html|xml|zip' : 'json|html|txt|xml|dat';
		return preg_match( '~^[^/\\\\\x00-\x1f]{1,160}\.(?:' . $extensions . ')$~iDu', $filename ) ? $filename : '';
	}

	private static function read_bricks_or_kadence( $content, string $framework, string $filename ): ?array {
		if ( ! preg_match( '/\.(?:json|html|txt)$/iD', $filename ) ) {
			$filename = '';
		}
		$bricks = $framework === 'bricks';
		if ( DEVTB_Site_Archive::matches( $content ) ) {
			return $bricks ? ( new DEVTB_Bricks_Site() )->archive( $content ) : ( new DEVTB_Kadence_Site() )->archive( $content );
		}
		if ( ! $bricks && ! is_string( $content ) ) {
			return null;
		}
		if ( ! $bricks && $filename !== '' ) {
			return ( new DEVTB_Kadence_Site() )->document( $content, $filename );
		}
		if ( is_string( $content ) && ! preg_match( '/^\s*[\[{]/', self::without_bom( $content ) ) ) {
			return null;
		}
		if ( is_string( $content ) && strlen( $content ) > self::MAX_INPUT ) {
			throw new \InvalidArgumentException( 'The site export exceeds 10 MB.' );
		}
		$data = self::object( is_string( $content ) ? json_decode( self::without_bom( $content ), true, 128 ) : $content );
		if ( $bricks && DEVTB_Bricks_Site::elements( $data ) && ( $filename !== '' || ! array_is_list( $data ) ) ) {
			return ( new DEVTB_Bricks_Site() )->template( $data, $filename ?: 'template.json' );
		}
		if ( ! $bricks && ( $data['__file'] ?? '' ) === 'wp_block' ) {
			$title = self::slug( self::text( $data['title'] ?? '' ) ) ?: 'pattern';
			return ( new DEVTB_Kadence_Site() )->document( $content, $title . '.json' );
		}
		return null;
	}

	public static function object( $value ): array {
		return is_array( $value ) ? $value : [];
	}

	public static function text( $value ): string {
		return is_string( $value ) || is_int( $value ) || is_float( $value ) ? (string) $value : '';
	}

	public static function without_bom( string $value ): string {
		return str_starts_with( $value, "\xEF\xBB\xBF" ) ? substr( $value, 3 ) : $value;
	}

	public static function slug( string $value ): string {
		return trim( preg_replace( '/[^a-z0-9]+/', '-', strtolower( $value ) ), '-' );
	}

	public static function document( string $id, string $title, string $kind, string $source, string $route, array $metadata = [] ): array {
		return $metadata + [
			'id' => $id, 'title' => $title, 'kind' => $kind, 'source' => $source, 'route' => $route, 'source_url' => '',
			'aliases' => [], 'source_counts' => [], 'rebuild' => [], 'css' => [], 'media_queries' => [], 'components' => [],
		];
	}

	/** Count visible elements and references independently of converter components. */
	public static function inventory( string $markup ): array {
		preg_match_all( '~<h[1-6]\b~i', $markup, $headings );
		$refs = [];
		foreach ( [ 'links' => [ 'a', 'href' ], 'images' => [ 'img', 'src' ] ] as $kind => [ $tag, $attribute ] ) {
			preg_match_all( '~<' . $tag . '\b[^>]*?\s' . $attribute . '=(?:"([^"]+)"|\'([^\']+)\')~i', $markup, $matches, PREG_SET_ORDER );
			$refs[$kind] = array_map( static fn( $match ) => html_entity_decode( $match[2] ?? $match[1], ENT_QUOTES | ENT_HTML5, 'UTF-8' ), $matches );
		}
		return [ 'counts' => [ 'headings' => count( $headings[0] ), 'links' => count( $refs['links'] ), 'images' => count( $refs['images'] ) ] ] + $refs;
	}

	public static function render( array $site, string $target ): array {
		$pages = $site['pages'];
		if ( $target === 'bootstrap' ) {
			$pages = array_values( array_filter( $pages, static fn( $page ) => empty( $page['layout_only'] ) ) );
		}
		if ( ! $pages || count( $pages ) > self::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'The site must contain between 1 and 150 convertible documents.' );
		}
		$converter = DEVTB_Converter_Factory::create( $target );
		$references = $outputs = [];
		foreach ( $pages as &$page ) {
			$anchor = 'devtb-site-' . self::slug( $page['id'] ) . '-' . substr( sha1( $page['route'] ), 0, 8 );
			$parts = array_filter( array_map( [ self::class, 'slug' ], explode( '/', $page['route'] ) ) );
			$output = ( $parts ? implode( '/', $parts ) : 'index' ) . '.html';
			if ( $site['source']['framework'] === 'bricks' && in_array( $page['kind'], [ 'header', 'footer' ], true ) ) {
				$output = 'templates/' . ( self::slug( $page['title'] ) ?: $page['kind'] ) . '.html';
			}
			if ( isset( $outputs[$output] ) ) {
				throw new \InvalidArgumentException( 'Two site documents resolve to the same output path.' );
			}
			$outputs[$output] = true;
			$page['anchor'] = $anchor;
			$page['output'] = $output;
			foreach ( [ $page['route'], $page['source_url'], ...$page['aliases'] ] as $ref ) {
				if ( $ref !== '' ) {
					$key = self::route_key( $ref );
					if ( isset( $references[$key] ) && $references[$key] !== $anchor ) {
						throw new \InvalidArgumentException( 'Two site documents claim the same source route.' );
					}
					$references[$key] = $anchor;
				}
			}
		}
		unset( $page );

		$manifest = $preflight = $sections = $stylesheet = [];
		$component_count = 0;
		$projected_size = 0;
		foreach ( $pages as $page ) {
			// Shared Divi slots appear in several previews; remove duplicate CSS rules.
			$stylesheet += array_fill_keys( $page['css'], true );
			$children = DEVTB_Universal::document_to_components( DEVTB_Universal::components_to_document( $page['components'] ) );
			$component_count += count( $children );
			$wrapper = new DEVTB_Component( [
				'type' => 'container', 'attributes' => [ '_semantic_tag' => 'article', '_element_id' => $page['anchor'] ],
				'children' => $children,
			] );
			$markup = $converter->convert( [ $wrapper ] );
			$projected_size += strlen( $markup );
			if ( $projected_size > 20 * 1024 * 1024 ) {
				throw new \InvalidArgumentException( 'The converted site output exceeds 20 MB.' );
			}
			$actual = self::inventory( $markup );
			$shortfalls = [];
			foreach ( $actual['counts'] as $kind => $count ) {
				if ( ( $page['source_counts'][$kind] ?? 0 ) > $count ) {
					$shortfalls[$kind] = $page['source_counts'][$kind] - $count;
				}
			}
			$unresolved = [];
			foreach ( $actual['links'] as $link ) {
				$key = self::route_key( $link );
				if ( str_starts_with( $link, '/' ) && ! str_starts_with( $link, '//' ) && ! isset( $references[$key] ) ) {
					$unresolved[] = $link;
				}
			}
			$remote = array_values( array_unique( array_filter( $actual['images'], static fn( $url ) => (bool) parse_url( $url, PHP_URL_HOST ) ) ) );
			$manifest[] = array_intersect_key( $page, array_flip( [ 'id', 'title', 'kind', 'source', 'route', 'source_url', 'aliases', 'output', 'anchor', 'placement' ] ) );
			$preflight[] = [
				'id' => $page['id'], 'source' => $page['source'], 'anchor' => $page['anchor'],
				'source_counts' => $page['source_counts'], 'generated_counts' => $actual['counts'],
				'shortfalls' => (object) $shortfalls, 'rebuild' => $page['rebuild'], 'unresolved_links' => array_values( array_unique( $unresolved ) ),
				'remote_images' => $remote, 'media_queries' => $page['media_queries'],
			] + array_intersect_key( $page, [ 'placement' => true ] );
			$sections[] = $target === 'bootstrap' ? self::preview_links( $markup, $references ) : $markup;
		}
		$markup = implode( "\n\n", $sections );
		if ( $stylesheet ) {
			$style = "<style>\n" . implode( "\n", array_keys( $stylesheet ) ) . "\n</style>";
			$markup = ( $target === 'gutenberg' ? "<!-- wp:html -->\n$style\n<!-- /wp:html -->" : $style ) . "\n\n" . $markup;
		}
		$shared = [ 'schema_version' => 1, 'source' => $site['source'], 'target' => $target, 'dependencies' => $site['dependencies'] ];
		$assignments = array_intersect_key( $site, array_flip( [ 'template_assignments', 'wordpress_templates' ] ) );
		return [
			'markup' => $markup, 'components' => $component_count,
			'report' => [
				'manifest' => $shared + [ 'pages' => $manifest, 'assets' => $site['assets'] ] + $assignments,
				'preflight' => $shared + [ 'pages' => $preflight, 'issues' => $site['issues'] ] + $assignments,
			],
		];
	}

	private static function route_key( string $url ): string {
		$url = DEVTB_Portable_Markup::url( $url );
		$parts = parse_url( $url );
		if ( ! $parts || $url === '' || str_starts_with( $url, '#' ) ) {
			return '';
		}
		$origin = isset( $parts['host'] ) ? ( $parts['scheme'] ?? '' ) . '://' . $parts['host'] . ( isset( $parts['port'] ) ? ':' . $parts['port'] : '' ) : '';
		$path = rtrim( $parts['path'] ?? '/', '/' ) ?: '/';
		$query = [];
		parse_str( $parts['query'] ?? '', $query );
		foreach ( [ 'page_id', 'p' ] as $key ) {
			if ( isset( $query[$key] ) && is_scalar( $query[$key] ) && ctype_digit( (string) $query[$key] ) ) {
				return $origin . $path . '?' . $key . '=' . $query[$key];
			}
		}
		return $origin . $path;
	}

	/** In the combined Bootstrap view, keep same-site links within the converted document. */
	private static function preview_links( string $markup, array $references ): string {
		return preg_replace_callback( '~(<a\b[^>]*?\shref=")([^"]+)(")~i', static function ( $match ) use ( $references ) {
			$url = html_entity_decode( $match[2], ENT_QUOTES | ENT_HTML5, 'UTF-8' );
			$key = self::route_key( $url );
			if ( ! isset( $references[$key] ) ) {
				return $match[0];
			}
			// Keep the original link, including query and fragment, available for separate pages.
			$fragment = parse_url( $url, PHP_URL_FRAGMENT );
			$target = is_string( $fragment ) && preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $fragment ) ? $fragment : $references[$key];
			return $match[1] . '#' . $target . $match[3] . ' data-devtb-source-url="' . esc_attr( $url ) . '"';
		}, $markup );
	}
}
