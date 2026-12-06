<?php
/**
 * Read native Kadence block markup and exported WordPress patterns.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Block_Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Archive;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Media;

final class DEVTB_Kadence_Site {
	private const DYNAMIC = [ 'kadence/posts', 'kadence/query', 'kadence/advanced-form', 'kadence/form', 'kadence/query-loop', 'kadence/query-filter' ];
	private DEVTB_Kadence_Parser $parser;
	private int $budget = 30000;

	public function __construct() {
		$this->parser = new DEVTB_Kadence_Parser( true );
	}

	public function document( string $content, string $member ): array {
		$page = $this->page( $content, $member );
		return $this->site( $page['kind'] === 'pattern' ? 'pattern-json' : 'block-html', [ $page ] );
	}

	public function archive( string $content ): array {
		return DEVTB_Site_Archive::read( $content, 'Kadence', function ( DEVTB_Site_Archive $archive ): array {
			$names = array_filter( $archive->names(), static fn( $name ) => ! str_starts_with( $name, '__MACOSX/' )
				&& preg_match( '/\.(?:html|txt|json)$/iD', $name ) );
			if ( ! $names || count( $names ) > Site::MAX_DOCUMENTS ) {
				throw new \InvalidArgumentException( 'The Kadence ZIP must contain between 1 and 150 block documents.' );
			}
			sort( $names, SORT_STRING );
			return $this->site( 'block-directory', array_map( fn( $name ) => $this->page( $archive->text( $name ), $name ), $names ) );
		} );
	}

	private function site( string $format, array $pages ): array {
		return [ 'source' => [ 'framework' => 'kadence', 'format' => $format, 'version' => null ],
			'pages' => $pages, 'assets' => [], 'dependencies' => [], 'issues' => [] ];
	}

	private function page( string $content, string $member ): array {
		if ( strlen( $content ) > Site::MAX_INPUT ) {
			throw new \InvalidArgumentException( 'The Kadence document exceeds 10 MB.' );
		}
		$content = Site::without_bom( $content );
		$kind = 'content';
		$title = pathinfo( $member, PATHINFO_FILENAME );
		if ( strtolower( pathinfo( $member, PATHINFO_EXTENSION ) ) === 'json' || str_starts_with( ltrim( $content ), '{' ) ) {
			$pattern = Site::object( json_decode( $content, true, 128, JSON_THROW_ON_ERROR ) );
			if ( ( $pattern['__file'] ?? null ) !== 'wp_block' || ! is_string( $pattern['content'] ?? null ) ) {
				throw new \InvalidArgumentException( 'Expected a WordPress pattern export with Kadence content.' );
			}
			$content = $pattern['content'];
			$title = Site::text( $pattern['title'] ?? '' ) ?: $title;
			$kind = 'pattern';
		}
		if ( ! $this->parser->is_valid_content( $content ) ) {
			throw new \InvalidArgumentException( 'No Kadence blocks were found in the document.' );
		}
		$counts = Site::inventory( $content )['counts'];
		$rebuild = [];
		$blocks = function_exists( 'parse_blocks' ) ? parse_blocks( $content ) : DEVTB_Block_Markup::parse( $content );
		$css = $media_queries = [];
		$components = $this->nodes( $blocks, $counts, $rebuild, $css, $media_queries );
		if ( ! $components ) {
			throw new \InvalidArgumentException( 'No portable Kadence blocks were found.' );
		}
		$media = new DEVTB_Site_Media();
		foreach ( $components as $component ) {
			$media->apply( $component );
		}

		$stem = preg_replace( '/\.[^.\/]+$/D', '', $member );
		$parts = array_filter( array_map( [ Site::class, 'slug' ], explode( '/', $stem ) ) );
		$route = '/' . implode( '/', $parts ) . '/';
		if ( in_array( $route, [ '/home/', '/index/', '//' ], true ) ) {
			$route = '/';
		}
		return Site::document( $member, $title, $kind, $member, $route, [
			'components' => $components, 'source_counts' => $counts, 'rebuild' => $rebuild,
			'css' => array_keys( $css ), 'media_queries' => array_keys( $media_queries ),
		] );
	}

	private function nodes( array $blocks, array &$counts, array &$rebuild, array &$css, array &$media_queries, int $depth = 0 ): array {
		if ( $depth > 100 ) {
			throw new \InvalidArgumentException( 'The Kadence block tree exceeds the supported nesting level.' );
		}
		$components = [];
		foreach ( $blocks as $block ) {
			if ( --$this->budget < 0 ) {
				throw new \InvalidArgumentException( 'The Kadence block tree exceeds the supported size.' );
			}
			$name = Site::text( $block['blockName'] ?? '' );
			$attrs = Site::object( $block['attrs'] ?? null );
			$html = trim( Site::text( $block['innerHTML'] ?? '' ) );
			foreach ( DEVTB_Kadence_Parser::portable_styles( $block ) as [ , $query, $rule ] ) {
				$css[ $rule ] = true;
				if ( $query !== '' ) {
					$media_queries[ $query ] = true;
				}
			}
			$children = $this->nodes( Site::object( $block['innerBlocks'] ?? null ), $counts, $rebuild, $css, $media_queries, $depth + 1 );
			if ( in_array( $name, self::DYNAMIC, true ) ) {
				$rebuild[] = [ 'type' => $name, 'element' => Site::text( $attrs['uniqueID'] ?? '' ),
					'reason' => 'Reconnect the dynamic query, filter, or form on the destination.' ];
			}
			if ( $name === 'kadence/singlebtn' && ! empty( $attrs['link'] ) && ! Site::inventory( $html )['links'] ) {
				++$counts['links'];
			}
			if ( in_array( $name, [ 'kadence/section', 'core/group', 'core/buttons' ], true ) || ( $name === 'kadence/advancedbtn' && $children ) ) {
				$component = new DEVTB_Component( [ 'type' => 'container' ] );
			} elseif ( in_array( $name, [ 'kadence/advancedheading', 'core/heading', 'kadence/singlebtn', 'kadence/advancedbtn', 'core/button',
				'kadence/rowlayout', 'kadence/column', 'core/columns', 'core/column', 'kadence/image', 'core/image', 'kadence/spacer', 'core/spacer', 'core/separator' ], true ) ) {
				$block['innerBlocks'] = [];
				$component = $this->parser->parse_element( $block );
				$this->normalize( $component, $name, $attrs, $html );
			} elseif ( $html !== '' ) {
				// Keep authored rich text and its links, including visible query/form fallback copy.
				$component = new DEVTB_Component( [ 'type' => $name === 'core/paragraph' ? 'text' : 'html', 'content' => $html ] );
			} else {
				array_push( $components, ...$children );
				continue;
			}

			$anchor = Site::text( $attrs['anchor'] ?? '' );
			if ( preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $anchor ) && in_array( $component->type, [ 'heading', 'container' ], true ) ) {
				$component->attributes['_element_id'] = $anchor;
			}
			if ( $children && ! in_array( $component->type, [ 'container', 'row', 'column' ], true ) ) {
				$component = new DEVTB_Component( [ 'type' => 'container', 'children' => [ $component, ...$children ] ] );
			} else {
				$component->children = $children;
			}
			$components[] = $component;
		}
		return $components;
	}

	private function normalize( DEVTB_Component $component, string $name, array $attrs, string $html ): void {
		if ( $component->type === 'heading' && empty( $attrs['level'] ) && preg_match( '/<h([1-6])\b/i', $html, $match ) ) {
			$component->attributes['level'] = (int) $match[1];
		}
		if ( $name === 'core/button' ) {
			$component->type = 'button';
			$component->attributes['url'] = self::attribute( $html, 'a', 'href' );
		}
		if ( $component->type === 'image' ) {
			$component->attributes['image_url'] = Site::text( $attrs['url'] ?? '' ) ?: self::attribute( $html, 'img', 'src' );
			$component->attributes['alt_text'] = Site::text( $attrs['alt'] ?? '' ) ?: self::attribute( $html, 'img', 'alt' );
		}
	}

	private static function attribute( string $markup, string $tag, string $attribute ): string {
		if ( preg_match( '~<' . $tag . '\b[^>]*?\s' . $attribute . '=([\'"])(.*?)\1~is', $markup, $match ) ) {
			return html_entity_decode( $match[2], ENT_QUOTES | ENT_HTML5, 'UTF-8' );
		}
		return '';
	}
}
