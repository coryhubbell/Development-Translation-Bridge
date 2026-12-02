<?php
/**
 * DIVI 5 Parser.
 *
 * DIVI 5 abandoned the `[et_pb_*]` shortcode format for the WordPress block
 * serialization spec, with the namespace `divi`. Pages now look like:
 *
 *     <!-- wp:divi/placeholder -->
 *       <!-- wp:divi/section {"module":{...},"builderVersion":"5.0.0"} -->
 *         <!-- wp:divi/row {...} -->
 *           <!-- wp:divi/column {...} -->
 *             <!-- wp:divi/text {...} /-->
 *           <!-- /wp:divi/column -->
 *         <!-- /wp:divi/row -->
 *       <!-- /wp:divi/section -->
 *     <!-- /wp:divi/placeholder -->
 *
 * This parser reuses WordPress core's `parse_blocks()` when available (same as
 * the Gutenberg parser) and falls back to a regex tokeniser. Block names are
 * filtered to the `divi/*` namespace and mapped to universal component types.
 *
 * Module attributes use responsive wrappers (`{"desktop":{"value":"..."}}`).
 * Desktop defaults land in content/attributes; tablet/phone breakpoints and
 * hover states canonicalize into metadata['responsive']['fields'] (see
 * DEVTB_Responsive_Helper) so they round-trip through conversions.
 *
 * @package DevelopmentTranslation_Bridge
 * @subpackage Translation_Bridge
 * @since 4.3.0
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Parser_Interface;
use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Responsive_Helper;
use DEVTB\TranslationBridge\Utils\DEVTB_JSON_Helper;

/**
 * Class DEVTB_DIVI5_Parser
 *
 * Parse DIVI 5 block markup into universal components.
 */
class DEVTB_DIVI5_Parser implements DEVTB_Parser_Interface {

	/**
	 * Local DIVI 5 block name (after the `divi/` prefix) → universal type.
	 *
	 * @var array<string, string>
	 */
	private array $block_map = [
		'placeholder'     => 'container',
		'section'         => 'container',
		'row'             => 'row',
		'column'          => 'column',
		'text'            => 'text',
		'heading'         => 'heading',
		'button'          => 'button',
		'image'           => 'image',
		'video'           => 'video',
		'audio'           => 'audio',
		'gallery'         => 'gallery',
		'divider'         => 'divider',
		'blurb'           => 'card',
		'testimonial'     => 'testimonial',
		'accordion'       => 'accordion',
		'accordion-item'  => 'accordion-item',
		'tabs'            => 'tabs',
		'tab'             => 'tab',
		'slider'          => 'slider',
		'slide'           => 'slide',
		'code'            => 'code',
		'pricing-table'   => 'pricing-table',
		'counter'         => 'counter',
		'progress'        => 'progress',
		'social-media'    => 'social-icons',
		'social-media-network' => 'social-icons',
		'cta'             => 'cta',
		'menu'            => 'nav',
		'icon'            => 'icon',
		'map'             => 'map',
		'countdown'       => 'countdown',
		'group'           => 'container',
	];

	/**
	 * @inheritDoc
	 */
	public function parse( $content ): array {
		$variables = [];
		$content = DEVTB_DIVI_Parser::unwrap_portability_export( $content, $variables );

		if ( ! is_string( $content ) || $content === '' ) {
			return [];
		}

		$blocks = $this->parse_blocks( $content );

		$components = [];
		foreach ( $blocks as $block ) {
			$component = $this->parse_block( $block, $variables );
			if ( $component ) {
				$components[] = $component;
			}
		}

		return $components;
	}

	/**
	 * Use WordPress's `parse_blocks()` when available; fall back to manual tokenisation.
	 *
	 * @param string $content Block-comment-delimited content.
	 * @return array<int, array<string, mixed>>
	 */
	private function parse_blocks( string $content ): array {
		if ( function_exists( 'parse_blocks' ) ) {
			return parse_blocks( $content );
		}

		return $this->manual_parse_blocks( $content );
	}

	/**
	 * Manual block tokeniser (mirrors DEVTB_Gutenberg_Parser::manual_parse_blocks).
	 *
	 * @param string $content Content to tokenise.
	 * @return array<int, array<string, mixed>>
	 */
	private function manual_parse_blocks( string $content ): array {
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

	/**
	 * Parse a single block into a universal component, filtering to `divi/*`.
	 *
	 * @param array $block Block data from parse_blocks().
	 * @return DEVTB_Component|null
	 */
	private function parse_block( array $block, array $variables = [] ): ?DEVTB_Component {
		$block_name = $block['blockName'] ?? '';
		if ( ! is_string( $block_name ) || strpos( $block_name, 'divi/' ) !== 0 ) {
			// Ignore non-divi blocks; recurse defensively into their innerBlocks
			// in case a divi tree is wrapped in a container.
			if ( ! empty( $block['innerBlocks'] ) ) {
				foreach ( $block['innerBlocks'] as $inner ) {
					$component = $this->parse_block( $inner, $variables );
					if ( $component ) {
						return $component;
					}
				}
			}
			return null;
		}

		$local_name     = substr( $block_name, strlen( 'divi/' ) );
		$universal_type = $this->block_map[ $local_name ] ?? 'unknown';
		$attrs          = is_array( $block['attrs'] ?? null ) ? $block['attrs'] : [];
		if ( $variables !== [] ) {
			$attrs = $this->resolve_variables( $attrs, $variables );
		}
		$inner_html     = trim( (string) ( $block['innerHTML'] ?? '' ) );

		$content = $this->extract_content( $local_name, $attrs, $inner_html );
		$attributes = $this->normalize_attributes( $local_name, $attrs );
		$children = $block['innerBlocks'] ?? [];
		if ( $local_name === 'contact-form' ) {
			$labels = [];
			foreach ( $children as $child ) {
				if ( ( $child['blockName'] ?? '' ) !== 'divi/contact-field' ) {
					continue;
				}
				$field = is_array( $child['attrs'] ?? null ) ? $child['attrs'] : [];
				$label = $this->text_value( $this->native_value( $field, 'fieldItem', 'innerContent' ) )
					?: $this->text_value( $this->native_value( $field, 'fieldItem', 'advanced', 'id' ) );
				$label = $this->resolve_variables( $label, $variables );
				if ( $label !== '' ) {
					$labels[] = $label;
				}
			}
			$button = $this->native_value( $attrs, 'button', 'innerContent' );
			$content = DEVTB_DIVI_Parser::render_contact_form( $labels, $this->text_value( $button['text'] ?? '' ) );
			$universal_type = 'html';
			$children = [];
		}

		$metadata = [
			'source_framework' => 'divi-5',
			'original_type'    => $block_name,
			'divi5_attrs'      => $attrs,
			'builder_version'  => $attrs['builderVersion'] ?? null,
		];

		$responsive_fields = $this->collect_responsive_fields( $attrs );
		if ( $responsive_fields !== [] ) {
			$metadata[ DEVTB_Responsive_Helper::METADATA_KEY ] = [ 'fields' => $responsive_fields ];
		}

		$component = new DEVTB_Component( [
			'type'       => $universal_type,
			'category'   => $this->get_category( $universal_type ),
			'attributes' => $attributes,
			'content'    => $content,
			'metadata'   => $metadata,
		] );

		// Recurse into innerBlocks (`column` → `text`, etc.)
		foreach ( $children as $inner ) {
			$child = $this->parse_block( $inner, $variables );
			if ( $child ) {
				$component->add_child( $child );
			}
		}

		return $component;
	}

	/**
	 * Resolve static export variables in decoded block attributes.
	 */
	private function resolve_variables( $value, array $variables ) {
		if ( is_array( $value ) ) {
			return array_map( fn( $child ) => $this->resolve_variables( $child, $variables ), $value );
		}
		$prefix = '$variable(';
		if ( ! is_string( $value ) || ! str_starts_with( $value, $prefix ) || ! str_ends_with( $value, ')$' ) ) {
			return $value;
		}

		$descriptor = json_decode( substr( $value, strlen( $prefix ), -2 ), true );
		$name = $descriptor['value']['name'] ?? null;
		if ( ( $descriptor['type'] ?? null ) !== 'content' || ! is_string( $name ) ) {
			return $value;
		}
		return $variables[ $name ] ?? $value;
	}

	/**
	 * Extract the human-readable content for a block from its attrs / innerHTML.
	 *
	 * DIVI 5 wraps content values in a responsive object — `{"desktop":{"value":"..."}}`.
	 * The desktop default is returned here; tablet/phone breakpoints and hover
	 * states are canonicalized separately by collect_responsive_fields().
	 *
	 * @param string $local_name DIVI 5 local block name (without `divi/` prefix).
	 * @param array  $attrs      Block attributes.
	 * @param string $inner_html Inner HTML (for container blocks).
	 * @return string
	 */
	private function extract_content( string $local_name, array $attrs, string $inner_html ): string {
		$content = $this->content_group( $attrs );

		switch ( $local_name ) {
			case 'text':
				return $this->desktop_value( $content['innerContent'] ?? $content['module'] ?? '' ) ?: $inner_html;
			case 'heading':
				return $this->text_value( $this->native_value( $attrs, 'title', 'innerContent' ) )
					?: ( $this->desktop_value( $content['text'] ?? $content['title'] ?? '' ) ?: $inner_html );
			case 'button':
				$button = $this->native_value( $attrs, 'button', 'innerContent' );
				return $this->text_value( $button['text'] ?? '' ) ?: $this->desktop_value( $content['text'] ?? '' );
			case 'code':
				return $this->desktop_value( $content['code'] ?? $content['html'] ?? $content['innerContent'] ?? '' );
			case 'image':
				return $this->desktop_value( $content['alt'] ?? '' );
			case 'blurb':
				return $this->desktop_value( $content['innerContent'] ?? $content['text'] ?? '' ) ?: $inner_html;
			default:
				return $inner_html !== '' ? $inner_html : (string) $this->desktop_value( $content['text'] ?? '' );
		}
	}

	/**
	 * Collect canonical responsive field data from a block's content group.
	 *
	 * Any content field carrying more than a single desktop default (tablet /
	 * phone breakpoints, hover states) canonicalizes into
	 * metadata['responsive']['fields'] so it survives round trips. Desktop
	 * defaults stay in content/attributes as before.
	 *
	 * @param array $attrs Block attributes.
	 * @return array<string, array<string, array<string, mixed>>>
	 */
	private function collect_responsive_fields( array $attrs ): array {
		$fields = [];
		foreach ( $this->content_group( $attrs ) as $field => $wrapper ) {
			$canonical = DEVTB_Responsive_Helper::divi5_wrapper_to_canonical( $wrapper );
			if ( $canonical !== null ) {
				$fields[ (string) $field ] = $canonical;
			}
		}
		return $fields;
	}

	/**
	 * Locate the content attribute group.
	 *
	 * Verified against the Divi 5 block-format docs: content lives in a
	 * TOP-LEVEL `content` group (`attrs.content.innerContent` etc.); the
	 * legacy proxy shape nested it under `module.content`, which is kept as
	 * a fallback for back-compat.
	 *
	 * @param array $attrs Block attributes.
	 * @return array
	 */
	private function content_group( array $attrs ): array {
		if ( is_array( $attrs['content'] ?? null ) ) {
			return $attrs['content'];
		}

		$module = is_array( $attrs['module'] ?? null ) ? $attrs['module'] : [];
		return is_array( $module['content'] ?? null ) ? $module['content'] : [];
	}

	/**
	 * Resolve a responsive DIVI 5 value to its desktop variant.
	 *
	 * @param mixed $value Responsive wrapper, scalar, or empty.
	 * @return string
	 */
	private function desktop_value( $value ): string {
		return $this->text_value( $this->unwrap_responsive_value( $value ) );
	}

	private function unwrap_responsive_value( $value ) {
		return is_array( $value ) ? ( $value['desktop']['value'] ?? $value['value'] ?? '' ) : $value;
	}

	private function text_value( $value ): string {
		return is_scalar( $value ) ? (string) $value : '';
	}

	private function native_value( array $attrs, string ...$path ) {
		$value = DEVTB_JSON_Helper::get( $attrs, implode( '.', $path ) );
		return $this->unwrap_responsive_value( $value );
	}

	/**
	 * Best-effort attribute normalisation from a DIVI 5 module bag.
	 *
	 * @param string $local_name DIVI 5 local block name.
	 * @param array  $attrs      Block attributes.
	 * @return array
	 */
	private function normalize_attributes( string $local_name, array $attrs ): array {
		$content = $this->content_group( $attrs );

		$normalized = [];

		if ( $local_name === 'button' ) {
			$button = $this->native_value( $attrs, 'button', 'innerContent' );
			$url = $this->text_value( $button['url'] ?? '' ) ?: $this->desktop_value( $content['url'] ?? '' );
			if ( $url !== '' ) {
				$normalized['url'] = $url;
			}
			$label = $this->text_value( $button['text'] ?? '' ) ?: $this->desktop_value( $content['text'] ?? '' );
			if ( $label !== '' ) {
				$normalized['label'] = $label;
			}
			if ( in_array( $button['urlNewWindow'] ?? $this->unwrap_responsive_value( $content['urlNewWindow'] ?? '' ), [ true, 'on', '_blank' ], true ) ) {
				$normalized['target'] = '_blank';
			}
		} elseif ( $local_name === 'image' ) {
			$image = $this->native_value( $attrs, 'image', 'innerContent' );
			$src = $this->text_value( $image['src'] ?? '' ) ?: $this->desktop_value( $content['src'] ?? '' );
			if ( $src !== '' ) {
				$normalized['image_url'] = $src;
			}
			$alt = $this->text_value( $image['alt'] ?? '' ) ?: $this->desktop_value( $content['alt'] ?? '' );
			if ( $alt !== '' ) {
				$normalized['alt_text'] = $alt;
			}
			$url = $this->desktop_value( $content['url'] ?? '' );
			if ( $url !== '' ) {
				$normalized['url'] = $url;
			}
		} elseif ( $local_name === 'heading' ) {
			$font = $this->native_value( $attrs, 'title', 'decoration', 'font', 'font' );
			$level = $this->text_value( $font['headingLevel'] ?? '' ) ?: $this->desktop_value( $content['level'] ?? $content['tag'] ?? '' );
			if ( $level !== '' ) {
				$normalized['level'] = $level;
			}
		} elseif ( $local_name === 'blurb' ) {
			$title = $this->native_value( $attrs, 'title', 'innerContent' );
			$normalized['title'] = $this->text_value( is_array( $title ) ? ( $title['text'] ?? '' ) : $title );
		} elseif ( $local_name === 'video' ) {
			$video = $this->native_value( $attrs, 'video', 'innerContent' );
			$url = $this->text_value( $video['src'] ?? '' ) ?: $this->desktop_value( $content['src'] ?? '' );
			if ( $url !== '' ) {
				$normalized['url'] = $url;
			}
		}

		return $normalized;
	}

	/**
	 * Map universal type → category.
	 *
	 * @param string $type Universal type.
	 * @return string
	 */
	private function get_category( string $type ): string {
		$categories = [
			'layout'      => [ 'container', 'row', 'column', 'spacer' ],
			'content'     => [ 'text', 'heading', 'image', 'card', 'blockquote' ],
			'media'       => [ 'video', 'audio', 'gallery', 'slider', 'slide' ],
			'interactive' => [ 'button', 'accordion', 'accordion-item', 'tabs', 'tab' ],
			'form'        => [ 'form' ],
			'data'        => [ 'counter', 'progress', 'pricing-table' ],
			'social'      => [ 'social-icons', 'testimonial' ],
			'navigation'  => [ 'nav' ],
		];

		foreach ( $categories as $category => $types ) {
			if ( in_array( $type, $types, true ) ) {
				return $category;
			}
		}

		return 'general';
	}

	/**
	 * @inheritDoc
	 */
	public function parse_element( $element ): ?DEVTB_Component {
		if ( is_string( $element ) ) {
			$components = $this->parse( $element );
			return $components[0] ?? null;
		}
		if ( is_array( $element ) ) {
			return $this->parse_block( $element );
		}
		return null;
	}

	/**
	 * @inheritDoc
	 */
	public function get_framework(): string {
		return 'divi-5';
	}

	/**
	 * @inheritDoc
	 */
	public function is_valid_content( $content ): bool {
		$content = DEVTB_DIVI_Parser::unwrap_portability_export( $content );
		if ( ! is_string( $content ) || $content === '' ) {
			return false;
		}
		return DEVTB_DIVI_Parser::is_divi5_payload( $content );
	}

	/**
	 * @inheritDoc
	 */
	public function get_supported_types(): array {
		return array_keys( $this->block_map );
	}
}
