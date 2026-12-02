<?php
/**
 * Restrict builder design values to portable, static CSS.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Utils;

final class DEVTB_Site_CSS {
	public const COLORS = [ 'color', 'background-color', 'border-color', 'outline-color' ];
	public const LENGTHS = [ 'font-size', 'line-height', 'letter-spacing', 'word-spacing', 'width', 'height', 'min-width', 'max-width',
		'min-height', 'max-height', 'row-gap', 'column-gap', 'gap', 'border-radius', 'border-width', 'margin', 'padding' ];
	private const TOKENS = [ 'font-weight', 'font-style', 'text-align', 'text-transform', 'text-decoration', 'display', 'flex-direction',
		'flex-wrap', 'justify-content', 'align-items', 'align-self', 'overflow', 'object-fit', 'border-style' ];

	public static function value( string $property, $raw ): string {
		if ( ! is_string( $raw ) && ! is_int( $raw ) && ! is_float( $raw ) ) {
			return '';
		}
		$value = trim( (string) $raw );
		if ( $value === '' || strlen( $value ) > 180 ) {
			return '';
		}
		if ( in_array( $property, self::COLORS, true ) ) {
			return preg_match( '~^(?:#[a-f0-9]{3,8}|[a-z]+|(?:rgba?|hsla?)\([0-9.+\-,%/ ]+\))$~iD', $value ) ? $value : '';
		}
		if ( $property === 'font-family' ) {
			return preg_match( '~^[ a-z0-9_,\'"-]+$~iD', $value ) ? $value : '';
		}
		if ( in_array( $property, self::TOKENS, true ) ) {
			return preg_match( '~^[a-z0-9 -]+$~iD', $value ) ? $value : '';
		}
		if ( in_array( $property, self::LENGTHS, true ) || preg_match( '/^(?:padding|margin)-(?:top|right|bottom|left)$/D', $property ) ) {
			$length = '(?:[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:px|em|rem|%|vw|vh|ch|vmin|vmax)?|auto|normal)';
			return preg_match( '~^' . $length . '$~iD', $value ) ? $value : '';
		}
		return '';
	}

	public static function rules( string $selector, array $properties ): string {
		$declarations = '';
		foreach ( $properties as $property => $value ) {
			$declarations .= "$property: $value; ";
		}
		return $selector . ' { ' . $declarations . '}';
	}
}
