<?php
/**
 * Convert Avada's ordered shortcode layouts to portable components.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup as Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Shortcode_Helper;

final class DEVTB_Avada_Layout {
	private const LAYOUTS = [
		'fusion_builder_container' => 'container', 'fusion_builder_row' => 'row', 'fusion_builder_row_inner' => 'row',
		'fusion_builder_column' => 'column', 'fusion_builder_column_inner' => 'column', 'fusion_nested_columns' => 'row',
	];
	private const GROUPS = [ 'fusion_accordion', 'fusion_content_boxes', 'fusion_counters_box', 'fusion_counters_circle',
		'fusion_flip_boxes', 'fusion_images', 'fusion_testimonials' ];
	private const SOCIAL = [ 'facebook', 'twitter', 'x', 'instagram', 'linkedin', 'youtube', 'vimeo', 'pinterest',
		'email', 'rss', 'tiktok', 'github', 'soundcloud', 'discord' ];
	private const INTEGRATION = '~\[/?(?<name>contact-form-7|rev_slider|layerslider|fusion_form|fusion_tb_section)\b[^\]]*\]~i';
	private array $counts = [];
	private array $rebuild = [];

	public function __construct( private array $attachments ) {}

	public function convert( string $source ): array {
		$this->counts = Site::inventory( $source )['counts'];
		$components = $this->components( DEVTB_Shortcode_Helper::tokenize( $source, 'fusion_' ) );
		ksort( $this->rebuild );
		return [ $components, $this->counts, array_values( $this->rebuild ) ];
	}

	private function components( array $nodes ): array {
		$components = [];
		foreach ( $nodes as $node ) {
			$component = $node->tag === '' ? $this->rich( $node->content ) : $this->element( $node );
			if ( $component ) {
				$components[] = $component;
			}
		}
		return $components;
	}

	private function element( \stdClass $node ): ?DEVTB_Component {
		$tag = $node->tag;
		$attrs = $node->attrs;
		[ $body, $nested ] = $this->body( $node->children );
		$href = Markup::url( $attrs['link'] ?? '' ) ?: Markup::url( $attrs['url'] ?? '' ) ?: Markup::url( $attrs['title_link'] ?? '' );
		if ( ! empty( $attrs['fusion_global'] ) ) {
			$this->review( 'global-element', 'Reconnect the shared Avada Library element.' );
		}
		if ( ! in_array( $attrs['hide_on_mobile'] ?? '', [ '', 'no', 'small-visibility,medium-visibility,large-visibility' ], true ) ) {
			$this->review( 'visibility', 'Review device visibility settings on the destination.' );
		}
		if ( ! empty( $attrs['conditional_render'] ) || ! empty( $attrs['conditional_rendering'] ) ) {
			$this->review( 'conditional-rendering', 'Recreate the Avada display conditions.' );
		}
		if ( isset( self::LAYOUTS[$tag] ) || in_array( $tag, self::GROUPS, true ) ) {
			if ( in_array( $tag, [ 'fusion_accordion', 'fusion_images', 'fusion_flip_boxes', 'fusion_counters_box', 'fusion_counters_circle' ], true ) ) {
				$this->review( $tag, 'Review the portable version of this Avada element.' );
			}
			return $this->layout( self::LAYOUTS[$tag] ?? 'container', $tag, $attrs, $this->components( $node->children ) );
		}
		if ( $tag === 'fusion_checklist' ) {
			return $this->checklist( $node->children );
		}

		$component = match ( $tag ) {
			'fusion_text', 'fusion_li_item' => $this->rich( $body ),
			'fusion_title' => $this->title( $body ?: ( $attrs['title'] ?? '' ), $attrs, $href ),
			'fusion_button' => $this->button( $body ?: ( $attrs['title'] ?? '' ), $attrs, $href ),
			'fusion_image', 'fusion_imageframe' => $this->image( $attrs, $body, $href ),
			'fusion_content_box', 'fusion_flip_box' => $this->card( $tag, $attrs, $body, $href ),
			'fusion_toggle' => $this->toggle( $attrs, $body ),
			'fusion_separator', 'fusion_section_separator' => new DEVTB_Component( [ 'type' => 'divider' ] ),
			'fusion_menu_anchor' => $this->layout( 'container', $tag, [ 'id' => $attrs['name'] ?? '' ], [] ),
			'fusion_code_block', 'fusion_code' => $this->code( $body, $tag ),
			'fusion_counter_box', 'fusion_counter_circle', 'fusion_progressbar', 'fusion_progress' => $this->rich( trim(
				$body . ' ' . esc_html( ( $attrs['value'] ?? $attrs['percentage'] ?? '' ) . ( $attrs['unit'] ?? '' ) ) ) ),
			'fusion_testimonial' => $this->rich( trim( $body . ' ' . esc_html( $attrs['name'] ?? '' ) . ' ' . esc_html( $attrs['company'] ?? '' ) ) ),
			'fusion_social_links', 'fusion_sharing_box' => $this->social( $attrs ),
			default => $this->placeholder( $tag, $body ?: ( $attrs['title'] ?? '' ) ),
		};
		if ( $nested ) {
			$children = $this->components( $nested );
			if ( $component ) {
				array_unshift( $children, $component );
			}
			return $this->layout( 'container', '', [], $children );
		}
		return $component;
	}

	private function body( array $children ): array {
		$text = '';
		$nested = [];
		foreach ( $children as $child ) {
			if ( $child->tag === '' ) {
				$text .= ( $text === '' ? '' : "\n" ) . $child->content;
			} else {
				$nested[] = $child;
			}
		}
		return [ $text, $nested ];
	}

	private function layout( string $type, string $tag, array $attrs, array $children ): DEVTB_Component {
		$layout = [];
		$id = $attrs['id'] ?? '';
		if ( preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $id ) && $type === 'container' ) {
			$layout['_element_id'] = $id;
		}
		if ( $tag === 'fusion_builder_container' ) {
			$layout['_semantic_tag'] = Markup::group_tag( $attrs['container_tag'] ?? 'section' );
		}
		if ( $type === 'column' ) {
			$size = $attrs['type'] ?? $attrs['width'] ?? '';
			if ( preg_match( '~^([1-9][0-9]{0,2})[_/]([1-9][0-9]{0,2})$~D', $size, $match ) && (int) $match[1] <= (int) $match[2] ) {
				$layout['column_width'] = round( 100 * (int) $match[1] / (int) $match[2], 4 );
			} elseif ( preg_match( '/^(\d+(?:\.\d+)?)%$/D', $size, $match ) && (float) $match[1] > 0 && (float) $match[1] <= 100 ) {
				$layout['column_width'] = (float) $match[1];
			}
		}
		$columns = array_filter( $children, static fn( $child ) => $child->type === 'column' );
		if ( $columns && $type !== 'column' ) {
			$width = round( 100 / count( $children ), 4 );
			$columns = array_map( static function ( DEVTB_Component $child ) use ( $width ): DEVTB_Component {
				if ( $child->type !== 'column' ) {
					$child = new DEVTB_Component( [ 'type' => 'column', 'children' => [ $child ] ] );
				}
				$child->attributes['column_width'] ??= $width;
				return $child;
			}, $children );
			if ( $type === 'container' ) {
				$children = [ new DEVTB_Component( [ 'type' => 'row', 'children' => $columns ] ) ];
			} else {
				$children = $columns;
			}
		}
		return new DEVTB_Component( [ 'type' => $type, 'attributes' => $layout, 'children' => $children ] );
	}

	private function title( string $body, array $attrs, string $href ): ?DEVTB_Component {
		if ( $body === '' ) {
			return null;
		}
		++$this->counts['headings'];
		$this->counts['links'] += $href !== '' ? 1 : 0;
		$level = preg_match( '/^h?([1-6])$/D', $attrs['size'] ?? '', $match ) ? (int) $match[1] : 2;
		$data = [ 'level' => $level ];
		if ( preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $attrs['id'] ?? '' ) ) {
			$data['_element_id'] = $attrs['id'];
		}
		$content = Markup::link( $this->safe( $body ), $href, ( $attrs['link_target'] ?? '' ) === '_blank' );
		return new DEVTB_Component( [ 'type' => 'heading', 'attributes' => $data, 'content' => $content ] );
	}

	private function button( string $body, array $attrs, string $href ): ?DEVTB_Component {
		$label = trim( wp_strip_all_tags( $body ) );
		if ( $href === '' ) {
			return $this->rich( $label );
		}
		++$this->counts['links'];
		if ( ( $attrs['target'] ?? '' ) === '_blank' ) {
			return $this->html( Markup::link( $this->safe( $label ), $href, true ) );
		}
		return new DEVTB_Component( [ 'type' => 'button', 'attributes' => [ 'url' => $href ], 'content' => $this->safe( $label ) ] );
	}

	private function image( array $attrs, string $body, string $href ): ?DEVTB_Component {
		$src = $attrs['src'] ?? '';
		$src = $src ?: ( $attrs['image'] ?? '' ) ?: $this->image_attribute( $body, 'src' );
		$id = $attrs['image_id'] ?? '';
		$id = $id ?: ( $attrs['attachment_id'] ?? '' ) ?: $src;
		$media = $this->attachments[$id] ?? [];
		if ( ctype_digit( $src ) || $src === '' ) {
			$src = $media['url'] ?? '';
			if ( $src === '' && preg_match( '~^(?:https?://|/)\S+$~iD', $body ) ) {
				$src = $body;
			}
		}
		$src = Markup::url( $src );
		if ( $src === '' ) {
			$this->review( 'missing-image', 'Resolve this image from the Avada Media Library.' );
			return null;
		}
		if ( $this->image_attribute( $body, 'src' ) === '' ) {
			++$this->counts['images'];
		}
		$alt = ( $attrs['alt'] ?? '' ) ?: ( $attrs['image_alt'] ?? '' ) ?: $this->image_attribute( $body, 'alt' ) ?: ( $media['alt'] ?? '' );
		$alt = html_entity_decode( $alt, ENT_QUOTES | ENT_HTML5, 'UTF-8' );
		$caption = ( $attrs['caption'] ?? '' ) ?: ( $attrs['caption_title'] ?? '' );
		if ( $href !== '' || $caption !== '' ) {
			$this->counts['links'] += $href !== '' ? 1 : 0;
			$img = '<img class="img-fluid" src="' . esc_attr( $src ) . '" alt="' . esc_attr( $alt ) . '">';
			$img = Markup::link( $img, $href, ( $attrs['linktarget'] ?? '' ) === '_blank' );
			return $this->html( $caption === '' ? $img : '<figure>' . $img . '<figcaption>' . $this->safe( $caption ) . '</figcaption></figure>' );
		}
		return new DEVTB_Component( [ 'type' => 'image', 'attributes' => [ 'image_url' => $src, 'alt_text' => $alt ] ] );
	}

	private function image_attribute( string $markup, string $name ): string {
		return preg_match( '~<img\b[^>]*?\s' . $name . '\s*=\s*(?:"([^"]*)"|\'([^\']*)\')~i', $markup, $match, PREG_UNMATCHED_AS_NULL )
			? ( $match[1] ?? $match[2] ) : '';
	}

	private function card( string $tag, array $attrs, string $body, string $href ): DEVTB_Component {
		$children = [];
		foreach ( $tag === 'fusion_flip_box' ? [ 'title_front', 'title_back' ] : [ 'title' ] as $field ) {
			if ( $heading = $this->title( $attrs[$field] ?? '', [ 'size' => '3' ], '' ) ) {
				$children[] = $heading;
			}
		}
		if ( ! empty( $attrs['image'] ) && ( $image = $this->image( $attrs, '', '' ) ) ) {
			$children[] = $image;
		}
		foreach ( [ $attrs['text_front'] ?? '', $body ] as $text ) {
			if ( $rich = $this->rich( $text ) ) {
				$children[] = $rich;
			}
		}
		if ( $href !== '' ) {
			++$this->counts['links'];
			$label = ( $attrs['linktext'] ?? '' ) ?: ( $attrs['link_text'] ?? '' ) ?: ( $attrs['title'] ?? '' ) ?: 'Read more';
			$children[] = $this->html( Markup::link( $this->safe( $label ), $href, ( $attrs['link_target'] ?? '' ) === '_blank' ) );
		}
		return $this->layout( 'container', $tag, [], $children );
	}

	private function checklist( array $children ): ?DEVTB_Component {
		$items = '';
		$extra = [];
		foreach ( $children as $child ) {
			if ( $child->tag === 'fusion_li_item' ) {
				[ $body, $nested ] = $this->body( $child->children );
				$items .= '<li>' . $this->safe( $body ) . '</li>';
				array_push( $extra, ...$nested );
			} else {
				$extra[] = $child;
			}
		}
		$components = $this->components( $extra );
		if ( $items !== '' ) {
			array_unshift( $components, $this->html( '<ul>' . $items . '</ul>' ) );
		}
		return $components ? $this->layout( 'container', '', [], $components ) : null;
	}

	private function toggle( array $attrs, string $body ): DEVTB_Component {
		$open = ( $attrs['open'] ?? '' ) === 'yes' ? ' open' : '';
		return $this->html( '<details' . $open . '><summary>' . $this->safe( $attrs['title'] ?? '' )
			. '</summary><div>' . $this->safe( $body ) . '</div></details>' );
	}

	private function social( array $attrs ): DEVTB_Component {
		$links = '';
		foreach ( self::SOCIAL as $platform ) {
			if ( $url = Markup::url( $attrs[$platform] ?? '' ) ) {
				++$this->counts['links'];
				$links .= '<li>' . Markup::link( esc_html( ucfirst( $platform ) ), $url ) . '</li>';
			}
		}
		$this->review( 'social-links', 'Review the destination social icons and links.' );
		return $links ? $this->html( '<ul>' . $links . '</ul>' ) : $this->placeholder( 'fusion_social_links', '' );
	}

	private function code( string $body, string $tag ): DEVTB_Component {
		$this->review( $tag, 'Review the original Avada code and reconnect its integrations.' );
		$decoded = base64_decode( preg_replace( '/\s+/', '', $body ), true );
		if ( $decoded !== false && preg_match( '//u', $decoded ) ) {
			$body = $decoded;
		}
		$this->integrations( $body );
		return $this->html( $this->literal( $body ) );
	}

	private function placeholder( string $tag, string $body ): DEVTB_Component {
		$this->review( $tag, 'Review or rebuild this Avada feature on the destination.' );
		$name = ucwords( str_replace( [ '_', '-' ], ' ', substr( $tag, 7 ) ) );
		$text = $body === '' ? '<p>Avada ' . esc_html( $name ) . ' needs destination setup.</p>' : $this->safe( $body );
		return $this->html( '<div class="devtb-unconverted" data-devtb-source="' . esc_attr( $tag ) . '">' . $text . '</div>' );
	}

	private function rich( string $body ): ?DEVTB_Component {
		$safe = $this->safe( $body );
		return $safe === '' ? null : new DEVTB_Component( [ 'type' => 'text', 'content' => $safe ] );
	}

	private function safe( string $body ): string {
		$this->integrations( $body );
		$stripped = preg_replace( '~\s+style\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+)~i', '', $body );
		if ( Markup::has_active_markup( $stripped ) ) {
			$this->review( 'active-markup', 'Review active content displayed as source text.' );
			return $this->literal( $body );
		}
		return str_replace( '[', '&#91;', Markup::clean( preg_replace( self::INTEGRATION, '', $stripped ) ) );
	}

	private function literal( string $body ): string {
		return '<pre class="text-wrap text-break">' . str_replace( '[', '&#91;', esc_html( $body ) ) . '</pre>';
	}

	private function integrations( string $body ): void {
		preg_match_all( self::INTEGRATION, $body, $matches );
		foreach ( $matches['name'] as $integration ) {
			$this->review( strtolower( $integration ), 'Reconnect the source plugin or layout.' );
		}
	}

	private function html( string $body ): DEVTB_Component {
		return new DEVTB_Component( [ 'type' => 'html', 'content' => $body ] );
	}

	private function review( string $type, string $reason ): void {
		$this->rebuild[$type] ??= [ 'type' => $type, 'count' => 0, 'reason' => $reason ];
		++$this->rebuild[$type]['count'];
	}
}
