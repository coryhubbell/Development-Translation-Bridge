<?php
/**
 * Static markup and URL handling for native migration inputs.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Utils;

class DEVTB_Portable_Markup {

	/** Retain destination-safe URLs without importing or fetching their contents. */
	public static function url( $value ): string {
		if ( ! is_string( $value ) ) {
			return '';
		}
		$value = trim( html_entity_decode( $value, ENT_QUOTES | ENT_HTML5, 'UTF-8' ) );
		$scheme = parse_url( $value, PHP_URL_SCHEME );
		if ( $scheme === false || preg_match( '/[\x00-\x20\\\\]/', $value ) ||
			( $scheme !== null && ! in_array( strtolower( $scheme ), [ 'http', 'https', 'mailto', 'tel' ], true ) ) ) {
			return '';
		}
		return $value;
	}

	public static function has_active_markup( string $markup ): bool {
		return (bool) preg_match(
			'~<\s*(?:script|style|iframe|object|embed|svg|math|base|link|meta|form)\b|\s(?:on[a-z]+|srcdoc|srcset|formaction|ping)\s*=~i',
			$markup
		);
	}

	/** Keep rich post markup. Display active markup as source for review. */
	public static function clean( string $markup ): string {
		if ( self::has_active_markup( $markup ) ) {
			return esc_html( $markup );
		}

		// Builder text may contain block comments. Keep its content inside the
		// generated block instead of letting source delimiters create new blocks.
		$markup = preg_replace( '/<!--.*?-->/s', '', $markup );
		return wp_kses_post( $markup );
	}

	/** Keep group tags in the set supported by the destination editors. */
	public static function group_tag( string $tag ): string {
		return in_array( $tag, [ 'section', 'article', 'main', 'aside', 'header', 'footer', 'nav' ], true ) ? $tag : 'div';
	}

	/** Render a content link without turning an unsupported URL into an action. */
	public static function link( string $markup, string $url, bool $new_tab = false ): string {
		if ( $url === '' ) {
			return $markup;
		}
		$target = $new_tab ? ' target="_blank" rel="noopener"' : '';
		return '<a href="' . esc_attr( $url ) . '"' . $target . '>' . $markup . '</a>';
	}
}
