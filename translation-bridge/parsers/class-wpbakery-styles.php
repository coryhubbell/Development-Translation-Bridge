<?php
/**
 * Carry portable WPBakery rules over to scoped migration classes.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

class DEVTB_WPBakery_Styles {

	private const WIDTH = '\(\s*(?:min|max)-width\s*:\s*\d{1,5}(?:\.\d+)?px\s*\)';
	private const PROPERTIES = '/^(?:(?:padding|margin)(?:-(?:top|right|bottom|left))?|border(?:-(?:top|right|bottom|left))?(?:-(?:width|style|color))?|border(?:-(?:top|bottom)-(?:left|right))?-radius|background-color|color|font-size|line-height|text-align|opacity|visibility)$/D';

	/** @return array{css: string, media_queries: string[], skipped: int} */
	public static function compile( string $css, array $hooks ): array {
		$css = preg_replace( '~/\*.*?\*/~s', '', $css );
		$media_pattern = '/^(?:(?:only\s+)?(?:screen|all)\s+and\s+)?' . self::WIDTH . '(?:\s+and\s+' . self::WIDTH . ')*$/iD';
		$rules = $queries = [];
		$skipped = 0;

		foreach ( self::blocks( $css, $skipped ) as [ $header, $body ] ) {
			if ( preg_match( '/^@media\s+(.+)$/isD', $header, $match ) ) {
				$query = preg_replace( '/\s+/', ' ', trim( $match[1] ) );
				if ( ! preg_match( $media_pattern, $query ) ) {
					++$skipped;
					continue;
				}
				$inner = '';
				foreach ( self::blocks( $body, $skipped ) as [ $selector, $declarations ] ) {
					$inner .= self::rule( $selector, $declarations, $hooks, $skipped );
				}
				if ( $inner !== '' ) {
					$rules[] = '@media ' . $query . '{' . $inner . '}';
					$queries[ $query ] = true;
				}
			} else {
				$rules[] = self::rule( $header, $body, $hooks, $skipped );
			}
		}

		return [ 'css' => implode( "\n", array_filter( $rules ) ), 'media_queries' => array_keys( $queries ), 'skipped' => $skipped ];
	}

	/** Read top-level rule blocks, leaving quoted CSS strings intact. */
	private static function blocks( string $css, int &$skipped ): \Generator {
		preg_match_all( <<<'REGEX'
~"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[;{}]~s
REGEX
		, $css, $tokens, PREG_OFFSET_CAPTURE );
		$depth = $start = $opening = 0;
		foreach ( ( $tokens[0] ?? [] ) as [ $token, $offset ] ) {
			if ( $token === ';' && $depth === 0 ) {
				if ( trim( substr( $css, $start, $offset - $start ) ) !== '' ) {
					++$skipped;
				}
				$start = $offset + 1;
			} elseif ( $token === '{' ) {
				if ( $depth++ === 0 ) {
					$opening = $offset;
				}
			} elseif ( $token === '}' && $depth > 0 && --$depth === 0 ) {
				yield [ trim( substr( $css, $start, $opening - $start ) ), substr( $css, $opening + 1, $offset - $opening - 1 ) ];
				$start = $offset + 1;
			}
		}
		if ( trim( substr( $css, $start ) ) !== '' ) {
			++$skipped;
		}
	}

	private static function rule( string $header, string $css, array $hooks, int &$skipped ): string {
		$selectors = [];
		foreach ( explode( ',', $header ) as $selector ) {
			if ( preg_match( '/^\.([a-zA-Z_][\w-]*)$/D', trim( $selector ), $match ) && isset( $hooks[ $match[1] ] ) ) {
				$selectors[] = '.' . $hooks[ $match[1] ];
			} else {
				++$skipped;
			}
		}
		if ( ! $selectors ) {
			return '';
		}

		$declarations = [];
		foreach ( explode( ';', $css ) as $part ) {
			if ( trim( $part ) === '' ) {
				continue;
			}
			[ $property, $raw ] = array_pad( explode( ':', $part, 2 ), 2, '' );
			$property = strtolower( trim( $property ) );
			$raw = trim( $raw );
			$value = rtrim( preg_replace( '/\s*!important$/iD', '', $raw ) );
			preg_match_all( '/([a-z-]+)\(/i', $value, $functions );
			$supported = preg_match( self::PROPERTIES, $property )
				|| ( $property === 'display' && in_array( $value, [ 'none', 'block', 'inline', 'inline-block', 'flex', 'inline-flex', 'grid', 'contents' ], true ) );
			if ( $supported && preg_match( '~^[\w#.%, +()/\-]+$~D', $value ) &&
				! array_diff( array_map( 'strtolower', $functions[1] ), [ 'rgb', 'rgba', 'hsl', 'hsla', 'calc', 'min', 'max', 'clamp' ] ) ) {
				$declarations[] = $property . ':' . $value . ( $value !== $raw ? '!important' : '' );
			} else {
				++$skipped;
			}
		}
		return $declarations ? implode( ',', $selectors ) . '{' . implode( ';', $declarations ) . '}' : '';
	}
}
