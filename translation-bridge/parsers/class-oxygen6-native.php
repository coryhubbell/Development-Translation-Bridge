<?php
/**
 * Normalize the native OxygenElements vocabulary.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup;

class DEVTB_Oxygen6_Native {

	private const HTML_TAGS = [
		'address', 'blockquote', 'details', 'dl', 'dt', 'dd', 'figure', 'figcaption',
		'li', 'ol', 'summary', 'table', 'tbody', 'td', 'th', 'thead', 'tr', 'ul', 'span', 'strong', 'em', 'pre',
	];
	private const CONTAINERS = [ 'Container', 'ContainerLink', 'ContainerShortcode', 'Section', 'Columns', 'Column', 'Div', 'Block' ];
	private const CODE_TYPES = [ 'Code', 'CodeBlock', 'CssCode', 'HtmlCode', 'JavaScriptCode', 'PhpCode' ];

	public static function normalize( DEVTB_Component $component, string $local, array $properties, array $fields ): DEVTB_Component {
		$tag    = strtolower( self::string( $properties['settings']['advanced']['tag'] ?? '' ) );
		$anchor = self::string( $properties['settings']['advanced']['id'] ?? '' );
		$text   = DEVTB_Portable_Markup::clean( self::string( $fields['text'] ?? $fields['title'] ?? '' ) );
		if ( $anchor !== '' && ! preg_match( '/\s/', $anchor ) ) {
			$component->attributes['_element_id'] = $anchor;
		}

		if ( in_array( $local, self::CONTAINERS, true ) ) {
			if ( $local === 'ContainerLink' ) {
				return self::html( $component, self::link( $fields, self::static_children( $component ) ?: $text ), true );
			}
			if ( in_array( $tag, self::HTML_TAGS, true ) ) {
				return self::html( $component, self::wrap( $component, $tag, self::static_children( $component ) ?: $text ), true );
			}
			$component->type = $local === 'Columns' ? 'row' : ( $local === 'Column' ? 'column' : 'container' );
			if ( $component->type === 'container' ) {
				$component->attributes['_semantic_tag'] = in_array( $tag, [ 'section', 'article', 'main', 'aside', 'header', 'footer', 'nav' ], true )
					? $tag : 'div';
			}
			if ( $text !== '' ) {
				array_unshift( $component->children, new DEVTB_Component( [ 'type' => 'text', 'content' => $text ] ) );
			}
			if ( $local === 'ContainerShortcode' ) {
				array_unshift( $component->children, new DEVTB_Component(
					[ 'type' => 'html', 'content' => self::marker( $local, self::string( $fields['shortcode'] ?? '' ) ) ]
				) );
			}
			return $component;
		}

		if ( in_array( $local, [ 'TextLink', 'Link', 'Button' ], true ) ) {
			return self::html( $component, self::link( $fields, $text ) );
		}
		if ( in_array( $local, [ 'Text', 'Heading', 'RichText', 'Paragraph' ], true ) ) {
			if ( ! preg_match( '/^h[1-6]$/', $tag ) && $local === 'Heading' ) {
				$tag = self::string( $fields['tags'] ?? 'h2' );
			}
			if ( preg_match( '/^h[1-6]$/', $tag ) ) {
				if ( strip_tags( $text ) !== $text ) {
					return self::html( $component, self::wrap( $component, $tag, $text ) );
				}
				$component->type = 'heading';
				$component->attributes['level'] = (int) substr( $tag, 1 );
				$component->content = html_entity_decode( $text, ENT_QUOTES | ENT_HTML5, 'UTF-8' );
				return self::with_children( $component );
			}
			if ( in_array( $tag, self::HTML_TAGS, true ) ) {
				return self::html( $component, self::wrap( $component, $tag, $text ) );
			}
			$component->type = 'text';
			$component->content = $text;
			return self::with_children( $component );
		}
		if ( $local === 'Image' ) {
			$image = is_array( $fields['image'] ?? null ) ? $fields['image'] : $fields;
			$media = is_array( $image['media'] ?? null ) ? $image['media'] : [];
			$url   = DEVTB_Portable_Markup::url( $image['url'] ?? $media['url'] ?? $fields['src'] ?? '' );
			$mode  = $image['alt_when_from_url'] ?? $image['alt'] ?? '';
			$alt   = $mode === 'decorative' ? '' : self::string(
				$image['custom_alt_when_from_url'] ?? $image['custom_alt'] ?? $media['alt'] ?? $media['alt_text']
				?? ( in_array( $mode, [ 'custom', 'from_media_library' ], true ) ? '' : $mode )
			);
			if ( $url === '' ) {
				return self::html( $component, self::marker( $local, $alt ) );
			}
			$component->type = 'image';
			$component->attributes += [ 'image_url' => $url, 'alt_text' => $alt ];
			return self::with_children( $component );
		}
		if ( in_array( $local, self::CODE_TYPES, true ) ) {
			$code = implode( "\n", array_filter( array_intersect_key( $fields, array_flip(
				[ 'html', 'html_code', 'code', 'php_code', 'css', 'css_code', 'js', 'js_code', 'javascript' ]
			) ), 'is_string' ) );
			return self::html( $component, $local === 'HtmlCode'
				? DEVTB_Portable_Markup::clean( $code )
				: '<pre>' . esc_html( $code ) . '</pre>' );
		}
		return self::html( $component, self::marker( $local, wp_strip_all_tags( $text ) ) );
	}

	private static function string( $value ): string {
		return is_string( $value ) ? $value : '';
	}

	private static function html( DEVTB_Component $component, string $markup, bool $children_rendered = false ): DEVTB_Component {
		$component->type = 'html';
		$component->content = $markup;
		if ( $children_rendered ) {
			$component->children = [];
		}
		return self::with_children( $component );
	}

	/** Leaf converters render only the leaf. Keep native children next to it. */
	private static function with_children( DEVTB_Component $component ): DEVTB_Component {
		if ( ! $component->children ) {
			return $component;
		}
		$children = $component->children;
		$component->children = [];
		return new DEVTB_Component( [
			'type'       => 'container',
			'attributes' => [ '_semantic_tag' => 'div' ],
			'children'   => [ $component, ...$children ],
		] );
	}

	private static function link( array $fields, string $markup ): string {
		$link = $fields['link'] ?? $fields['url'] ?? '';
		$href = is_array( $link ) ? ( $link['url'] ?? '' ) : $link;
		$external = ( is_array( $link ) && ( $link['target'] ?? '' ) === '_blank' )
			|| in_array( $fields['open_in_new_tab'] ?? false, [ true, 'true', '1' ], true );
		return DEVTB_Portable_Markup::link( $markup, DEVTB_Portable_Markup::url( $href ), $external );
	}

	private static function marker( string $type, string $text ): string {
		return '<div class="devtb-unconverted" data-devtb-source="oxygen-6:' . esc_attr( $type ) . '">'
			. esc_html( $text !== '' ? $text : $type ) . '</div>';
	}

	private static function wrap( DEVTB_Component $component, string $tag, string $body ): string {
		$anchor = $component->get_attribute( '_element_id', '' );
		$attr = $anchor !== '' ? ' id="' . esc_attr( $anchor ) . '"' : '';
		return "<{$tag}{$attr}>{$body}</{$tag}>";
	}

	/** Render nested children in semantic structures that Gutenberg stores as HTML. */
	private static function static_children( DEVTB_Component $component ): string {
		$html = '';
		foreach ( $component->children as $child ) {
			$html .= match ( $child->type ) {
				'heading' => self::wrap( $child, 'h' . $child->get_attribute( 'level', 2 ), esc_html( $child->content ) ),
				'text'    => self::wrap( $child, 'p', $child->content ),
				'image'   => '<img src="' . esc_attr( $child->get_attribute( 'image_url', '' ) ) . '" alt="'
					. esc_attr( $child->get_attribute( 'alt_text', '' ) ) . '">',
				'html'    => $child->content,
				default   => self::wrap( $child, $child->get_attribute( '_semantic_tag', 'div' ), self::static_children( $child ) ),
			};
		}
		return $html;
	}
}
