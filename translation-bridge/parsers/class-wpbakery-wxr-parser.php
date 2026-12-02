<?php
/**
 * Read native WPBakery WordPress exports without running builder shortcodes.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Shortcode_Helper;

class DEVTB_WPBakery_WXR_Parser {

	private const CONTENT_NS = 'http://purl.org/rss/1.0/modules/content/';
	private const REBUILD = 'Reconnect this shortcode or builder feature on the destination.';

	public static function matches( string $content ): bool {
		return (bool) preg_match( '/^(?:\xEF\xBB\xBF)?(?:\s++|<!--.*?-->)*<(?:(?:\?xml|rss)\b|!DOCTYPE\b)/is', $content );
	}

	/** @return array{components: DEVTB_Component[], report: array} */
	public function parse( string $xml ): array {
		$items = self::read_items( $xml );
		$media = [];
		foreach ( $items as $item ) {
			if ( $item['type'] === 'attachment' && $item['id'] !== '' ) {
				$uri = DEVTB_Portable_Markup::url( $item['attachment'] );
				if ( $uri !== '' ) {
					$media[ $item['id'] ] = [ 'image_url' => $uri, 'alt_text' => $item['meta']['_wp_attachment_image_alt'] ?? '' ];
				}
			}
		}
		$components = $manifest = $preflight = [];
		foreach ( $items as $index => $item ) {
			if ( ! in_array( $item['type'], [ 'page', 'post' ], true ) || ! preg_match( '/\[vc_[a-z_]+\b/i', $item['content'] ) ) {
				continue;
			}
			$scope = 'devtb-wpb-' . substr( hash( 'sha256', $item['url'] . ':' . $item['id'] . ':' . $index ), 0, 12 );
			$nodes = self::tokenize( $item['content'] );
			$hooks = $style_sources = $rebuild = [];
			$children = $this->components( $nodes, $scope, $media, $hooks, $style_sources, $rebuild );
			if ( ! $children ) {
				$rebuild['content'] = 'No portable components were found in the exported page.';
			}
			foreach ( [ '_wpb_shortcodes_custom_css', '_wpb_post_custom_css' ] as $key ) {
				if ( ! empty( $item['meta'][ $key ] ) ) {
					$style_sources[] = $item['meta'][ $key ];
				}
			}
			$styles = DEVTB_WPBakery_Styles::compile( implode( "\n", array_unique( $style_sources ) ), $hooks );
			if ( $styles['css'] !== '' ) {
				array_unshift( $children, new DEVTB_Component( [ 'type' => 'html', 'content' => '<style>' . $styles['css'] . '</style>' ] ) );
			}
			if ( $styles['skipped'] > 0 ) {
				$rebuild['css'] = 'Review unsupported or unmatched source CSS (' . $styles['skipped'] . ').';
			}
			$components[] = new DEVTB_Component( [
				'type'       => 'container',
				'attributes' => [ '_semantic_tag' => 'article', '_element_id' => $scope ],
				'children'   => $children,
			] );
			$manifest[] = [
				'id'         => $item['id'],
				'title'      => $item['title'],
				'kind'       => $item['type'],
				'slug'       => $item['slug'],
				'source_url' => DEVTB_Portable_Markup::url( $item['url'] ),
				'anchor'     => $scope,
			];
			$preflight[] = [ 'anchor' => $scope, 'media_queries' => $styles['media_queries'], 'rebuild' => $rebuild ];
		}
		return [
			'components' => $components,
			'report' => [
				'manifest'  => [ 'schema_version' => 1, 'source' => [ 'framework' => 'wpbakery', 'format' => 'wordpress-wxr' ], 'pages' => $manifest ],
				'preflight' => [ 'schema_version' => 1, 'pages' => $preflight ],
			],
		];
	}

	/** Copy only direct WordPress export fields from the parsed XML. */
	private static function read_items( string $xml ): array {
		if ( ! class_exists( '\DOMDocument' ) ) {
			throw new \InvalidArgumentException( 'WordPress export conversion requires the PHP DOM extension.' );
		}
		// WordPress emits UTF-8. Reject XML declarations that could load or expand entities.
		if ( preg_match( '/<!\s*(?:DOCTYPE|ENTITY)\b/i', str_replace( "\0", '', $xml ) ) ) {
			throw new \InvalidArgumentException( 'WordPress exports must not include entity declarations.' );
		}
		$doc = new \DOMDocument();
		if ( ! $doc->loadXML( $xml, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING | LIBXML_COMPACT ) || $doc->doctype !== null ) {
			throw new \InvalidArgumentException( 'Expected a valid WordPress WXR export.' );
		}
		$xpath = new \DOMXPath( $doc );
		$version = $xpath->query( '/rss/channel/*[local-name()="wxr_version" and (starts-with(namespace-uri(),"http://wordpress.org/export/") or starts-with(namespace-uri(),"https://wordpress.org/export/"))]' )->item( 0 );
		if ( ! $version ) {
			throw new \InvalidArgumentException( 'Expected a WordPress WXR export.' );
		}
		$xpath->registerNamespace( 'wp', $version->namespaceURI );
		$xpath->registerNamespace( 'content', self::CONTENT_NS );
		$items = [];
		foreach ( $xpath->query( '/rss/channel/item' ) as $item ) {
			$meta = [];
			foreach ( $xpath->query( './wp:postmeta', $item ) as $entry ) {
				$key = $xpath->evaluate( 'string(wp:meta_key)', $entry );
				if ( in_array( $key, [ '_wpb_shortcodes_custom_css', '_wpb_post_custom_css', '_wp_attachment_image_alt' ], true ) ) {
					$meta[ $key ] = $xpath->evaluate( 'string(wp:meta_value)', $entry );
				}
			}
			$items[] = [
				'id'         => $xpath->evaluate( 'string(wp:post_id)', $item ),
				'type'       => $xpath->evaluate( 'string(wp:post_type)', $item ),
				'title'      => $xpath->evaluate( 'string(title)', $item ),
				'slug'       => $xpath->evaluate( 'string(wp:post_name)', $item ),
				'url'        => $xpath->evaluate( 'string(link)', $item ),
				'content'    => $xpath->evaluate( 'string(content:encoded)', $item ),
				'attachment' => $xpath->evaluate( 'string(wp:attachment_url)', $item ),
				'meta'       => $meta,
			];
		}
		return $items;
	}

	/** Tokenize nested shortcodes and keep unwrapped HTML in document order. */
	private static function tokenize( string $content ): array {
		$pattern = <<<'REGEX'
~(?<!\[)\[(?<close>/)?(?<tag>[a-z][\w-]*)(?<attrs>(?:\s+(?:[^\]"']|"[^"]*"|'[^']*')*?)?)(?<self>/)?\](?!\])~i
REGEX;
		preg_match_all( $pattern, $content, $tokens, PREG_SET_ORDER | PREG_OFFSET_CAPTURE | PREG_UNMATCHED_AS_NULL );
		$closing = [];
		foreach ( $tokens as $token ) {
			$tag = strtolower( $token['tag'][0] );
			if ( $token['close'][0] ) {
				$closing[ $tag ] = ( $closing[ $tag ] ?? 0 ) + 1;
			}
		}
		$root = (object) [ 'tag' => '', 'children' => [] ];
		$stack = [ $root ];
		$cursor = 0;
		foreach ( $tokens as $token ) {
			[ $raw, $offset ] = $token[0];
			$tag = strtolower( $token['tag'][0] );
			self::append_text( $stack[ count( $stack ) - 1 ], substr( $content, $cursor, $offset - $cursor ) );
			$cursor = $offset + strlen( $raw );
			if ( $token['close'][0] ) {
				--$closing[ $tag ];
				for ( $i = count( $stack ) - 1; $i > 0; --$i ) {
					if ( $stack[ $i ]->tag === $tag ) {
						array_splice( $stack, $i );
						break;
					}
				}
				continue;
			}
			$node = (object) [ 'tag' => $tag, 'attrs' => DEVTB_Shortcode_Helper::parse_attributes( $token['attrs'][0] ?? '' ), 'children' => [] ];
			$stack[ count( $stack ) - 1 ]->children[] = $node;
			if ( ! $token['self'][0] && ( $closing[ $tag ] ?? 0 ) > 0 ) {
				$stack[] = $node;
			}
		}
		self::append_text( $stack[ count( $stack ) - 1 ], substr( $content, $cursor ) );
		return $root->children;
	}

	private static function append_text( \stdClass $parent, string $content ): void {
		if ( trim( $content ) !== '' ) {
			$parent->children[] = (object) [ 'tag' => '', 'content' => trim( $content ) ];
		}
	}

	/** Normalize the portable subset and keep builder-only features visible. */
	private function components( array $nodes, string $scope, array $media, array &$hooks, array &$css, array &$rebuild ): array {
		$components = [];
		foreach ( $nodes as $node ) {
			if ( $node->tag === '' ) {
				$content = DEVTB_Portable_Markup::clean( $node->content );
				// Gutenberg's paragraph block cannot serialize arbitrary source
				// attributes. Keep those paragraphs in a portable HTML block.
				$type = preg_match( '/<p\s+[^>]/i', $content ) ? 'html' : 'text';
				if ( $content !== '' ) {
					$components[] = new DEVTB_Component( [ 'type' => $type, 'content' => $content ] );
				}
				if ( $content !== $node->content ) {
					$rebuild['markup'] = 'Review HTML that was filtered or preserved as escaped source.';
				}
				continue;
			}
			$attrs = $node->attrs;
			$inline = html_entity_decode( $attrs['css'] ?? '', ENT_QUOTES | ENT_HTML5, 'UTF-8' );
			if ( $inline !== '' ) {
				$css[] = $inline;
			}
			preg_match_all( '/\bvc_custom_\d+\b/', $inline, $design );
			$aliases = array_unique( [ ...$design[0], ...preg_split( '/\s+/', trim( $attrs['el_class'] ?? '' ), -1, PREG_SPLIT_NO_EMPTY ) ] );
			$classes = [];
			foreach ( $aliases as $alias ) {
				if ( preg_match( '/^[a-zA-Z_][\w-]*$/D', $alias ) ) {
					$classes[] = $hooks[ $alias ] ??= $scope . '-' . substr( hash( 'sha256', $alias ), 0, 10 );
				}
			}
			$children = $this->components( $node->children, $scope, $media, $hooks, $css, $rebuild );
			$component = $this->component( $node->tag, $attrs, $children, $media, $rebuild );
			if ( $classes ) {
				$class = [ '_site_style_class' => implode( ' ', $classes ) ];
				if ( in_array( $component->type, [ 'container', 'column', 'row' ], true ) ) {
					$component->attributes += $class;
				} else {
					$component = new DEVTB_Component( [ 'type' => 'container', 'attributes' => $class + [ '_semantic_tag' => 'div' ], 'children' => [ $component ] ] );
				}
			}
			$components[] = $component;
		}
		return $components;
	}

	private function component( string $tag, array $attrs, array $children, array $media, array &$rebuild ): DEVTB_Component {
		$layout = [
			'vc_section' => 'container', 'vc_row' => 'row', 'vc_row_inner' => 'row',
			'vc_column' => 'column', 'vc_column_inner' => 'column',
			'vc_column_text' => 'container', 'vc_wp_text' => 'container',
		];
		if ( isset( $layout[ $tag ] ) ) {
			$type = $layout[ $tag ];
			$layout_attrs = $type === 'container' ? [ '_semantic_tag' => 'div' ] : [];
			if ( $type === 'column' && preg_match( '~^([1-9]\d*)/([1-9]\d*)$~D', $attrs['width'] ?? '', $fraction ) &&
				(float) $fraction[1] <= (float) $fraction[2] && is_finite( (float) $fraction[2] ) ) {
				$layout_attrs['column_width'] = round( 100 * ( (float) $fraction[1] / (float) $fraction[2] ), 4 );
			}
			if ( $type === 'row' && in_array( 'column', array_column( $children, 'type' ), true ) ) {
				$children = array_map( static fn( $child ) => $child->type === 'column' ? $child : new DEVTB_Component(
					[ 'type' => 'column', 'children' => [ $child ] ]
				), $children );
			}
			return new DEVTB_Component( [ 'type' => $type, 'attributes' => $layout_attrs, 'children' => $children ] );
		}

		$data = match ( $tag ) {
			'vc_custom_heading' => [
				'type' => 'heading',
				'attributes' => [ 'level' => preg_match( '/(?:^|\|)tag:h([1-6])(?:\||$)/', $attrs['font_container'] ?? '', $match ) ? (int) $match[1] : 2 ],
				'content' => self::text( $attrs['text'] ?? '' ),
			],
			'vc_btn', 'vc_button', 'vc_button2' => [
				'type' => 'html',
				'content' => self::button( $attrs ),
			],
			'vc_single_image' => self::image( $attrs, $media, $rebuild ),
			'vc_separator' => [ 'type' => 'divider' ],
			'vc_empty_space' => [ 'type' => 'spacer' ],
			default => self::fallback( $tag, $attrs, $rebuild ),
		};
		$component = new DEVTB_Component( $data );
		if ( $children ) {
			// Preserve content nested in a builder-only or otherwise leaf widget.
			return new DEVTB_Component( [
				'type' => 'container', 'attributes' => [ '_semantic_tag' => 'div' ],
				'children' => [ $component, ...$children ],
			] );
		}
		return $component;
	}

	private static function text( string $value ): string {
		return html_entity_decode( wp_strip_all_tags( $value ), ENT_QUOTES | ENT_HTML5, 'UTF-8' );
	}

	private static function button( array $attrs ): string {
		$link = [];
		foreach ( explode( '|', $attrs['link'] ?? '' ) as $part ) {
			[ $key, $value ] = array_pad( explode( ':', $part, 2 ), 2, '' );
			$link[ $key ] = rawurldecode( $value );
		}
		$label = esc_html( self::text( $attrs['title'] ?? $attrs['text'] ?? $link['title'] ?? '' ) );
		return DEVTB_Portable_Markup::link( $label, DEVTB_Portable_Markup::url( $link['url'] ?? '' ), trim( $link['target'] ?? '' ) === '_blank' );
	}

	private static function image( array $attrs, array $media, array &$rebuild ): array {
		$id = $attrs['image'] ?? '';
		$image = $media[ $id ] ?? [];
		$url = DEVTB_Portable_Markup::url( $attrs['source_external_url'] ?? $image['image_url'] ?? ( ctype_digit( $id ) ? '' : $id ) );
		if ( $url === '' ) {
			return self::fallback( 'vc_single_image', [ 'title' => $id ], $rebuild );
		}
		return [ 'type' => 'image', 'attributes' => [ 'image_url' => $url, 'alt_text' => self::text( $attrs['alt'] ?? $image['alt_text'] ?? '' ) ] ];
	}

	private static function fallback( string $tag, array $attrs, array &$rebuild ): array {
		$rebuild[ $tag ] = self::REBUILD;
		$label = self::text( $attrs['title'] ?? $attrs['text'] ?? '' );
		return [
			'type' => 'html',
			'content' => '<div class="devtb-unconverted" data-devtb-source="wpbakery:' . esc_attr( $tag ) . '">'
				. esc_html( $label !== '' ? $label . ' (' . $tag . ')' : $tag ) . '</div>',
		];
	}
}
