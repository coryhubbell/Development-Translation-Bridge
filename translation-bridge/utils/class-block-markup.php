<?php
/**
 * WordPress block-comment tokenizer for the standalone PHP runtime.
 *
 * @package DevelopmentTranslation_Bridge
 * @subpackage Translation_Bridge
 */

namespace DEVTB\TranslationBridge\Utils;

class DEVTB_Block_Markup {

	/**
	 * Parse nested blocks without duplicating child blocks as roots.
	 *
	 * @return array<int, array<string, mixed>>
	 */
	public static function parse( string $content ): array {
		$roots = [];
		$stack = [];
		$append = static function ( array $block ) use ( &$roots, &$stack ): void {
			if ( $stack === [] ) {
				$roots[] = $block;
			} else {
				$stack[ array_key_last( $stack ) ]['innerBlocks'][] = $block;
			}
		};

		$pattern = '/<!--\s+(\/)?wp:([a-z0-9_\-\/]+)(?:\s+(\{.*?\}))?\s+(\/)?-->/s';
		preg_match_all( $pattern, $content, $matches, PREG_OFFSET_CAPTURE | PREG_SET_ORDER );
		$cursor = 0;
		foreach ( $matches as $match ) {
			[ $token, $offset ] = $match[0];
			$parent = array_key_last( $stack );
			if ( $parent !== null ) {
				$stack[ $parent ]['innerHTML'] .= substr( $content, $cursor, $offset - $cursor );
			}
			$cursor = $offset + strlen( $token );
			$name = $match[2][0];
			if ( ! str_contains( $name, '/' ) ) {
				$name = 'core/' . $name;
			}

			if ( $match[1][0] === '/' ) {
				if ( $parent !== null && $stack[ $parent ]['blockName'] === $name ) {
					$append( array_pop( $stack ) );
				}
				continue;
			}

			$attrs = json_decode( $match[3][0] ?? '', true );
			$block = [
				'blockName'   => $name,
				'attrs'       => is_array( $attrs ) ? $attrs : [],
				'innerHTML'   => '',
				'innerBlocks' => [],
			];
			if ( ( $match[4][0] ?? '' ) === '/' ) {
				$append( $block );
			} else {
				$stack[] = $block;
			}
		}

		if ( $stack !== [] ) {
			$stack[ array_key_last( $stack ) ]['innerHTML'] .= substr( $content, $cursor );
		}
		while ( $stack !== [] ) {
			$append( array_pop( $stack ) );
		}

		return $roots;
	}
}
