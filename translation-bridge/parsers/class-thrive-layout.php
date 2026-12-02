<?php
/**
 * Convert Thrive editor HTML to static markup and destination components.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup as Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Media;

final class DEVTB_Thrive_Layout {
	private const OMIT = [ 'head', 'title', 'script', 'style', 'iframe', 'object', 'embed', 'svg', 'math', 'template', 'noscript' ];
	private const RAW = [ 'a', 'abbr', 'b', 'blockquote', 'br', 'cite', 'code', 'details', 'dl', 'em', 'figure', 'form',
		'i', 'mark', 'ol', 'pre', 's', 'small', 'span', 'strong', 'sub', 'sup', 'table', 'u', 'ul' ];
	private const SAFE = [ 'a', 'abbr', 'article', 'aside', 'b', 'blockquote', 'br', 'caption', 'cite', 'code', 'dd', 'details',
		'div', 'dl', 'dt', 'em', 'figcaption', 'figure', 'footer', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'header', 'hr',
		'i', 'img', 'label', 'li', 'main', 'mark', 'nav', 'ol', 'p', 'pre', 's', 'section', 'small', 'span', 'strong', 'sub',
		'summary', 'sup', 'table', 'tbody', 'td', 'th', 'thead', 'tfoot', 'tr', 'u', 'ul' ];
	private const BUTTONS = [ 'tcb-button-block', 'thrv_button_shortcode' ];
	private const LEGACY_WIDTHS = [ 'tve_one_half' => 50, 'tve_one_third' => 33.3333, 'tve_two_third' => 66.6667,
		'tve_one_fourth' => 25, 'tve_three_fourth' => 75 ];
	private array $rebuild = [];

	public function __construct( private ?DEVTB_Site_Media $media ) {}

	public function convert( string $content ): array {
		if ( ! class_exists( '\DOMDocument' ) ) {
			throw new \InvalidArgumentException( 'Thrive conversion requires the PHP DOM extension.' );
		}
		$dom = new \DOMDocument();
		$html = '<!doctype html><html><head><meta charset="UTF-8"></head><body>' . $content . '</body></html>';
		if ( ! $dom->loadHTML( $html, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING | LIBXML_COMPACT ) ) {
			throw new \InvalidArgumentException( 'The Thrive export is not readable HTML.' );
		}
		$elements = $dom->getElementsByTagName( '*' );
		if ( $elements->length > 30000 ) {
			throw new \InvalidArgumentException( 'The Thrive layout contains more than 30,000 elements.' );
		}
		foreach ( $elements as $element ) {
			$this->inspect( $element );
		}
		preg_match_all( '/\[\/?((?:thrive_|tve_|tva_|tcb[_-])[\w-]*)\b[^\]]*\]/i', $content, $matches );
		foreach ( $matches[1] as $tag ) {
			$this->review( strtolower( $tag ), 'Reconnect this Thrive shortcode on the destination.' );
		}
		$body = $dom->getElementsByTagName( 'body' )->item( 0 );
		$components = $body ? $this->children( $body ) : [];
		ksort( $this->rebuild );
		return [ $components, array_values( $this->rebuild ) ];
	}

	private function children( \DOMNode $parent ): array {
		$components = [];
		foreach ( $parent->childNodes as $node ) {
			$component = null;
			if ( $node instanceof \DOMElement ) {
				$component = $this->node( $node );
			} elseif ( $node instanceof \DOMText && trim( $node->nodeValue ) !== '' ) {
				$component = new DEVTB_Component( [ 'type' => 'text', 'content' => $this->text( trim( $node->nodeValue ) ) ] );
			}
			if ( $component ) {
				$components[] = $component;
			}
		}
		return $components;
	}

	private function node( \DOMElement $node ): ?DEVTB_Component {
		$tag = $node->tagName;
		$classes = $this->classes( $node );
		if ( in_array( $tag, self::OMIT, true ) ) {
			return null;
		}
		if ( array_intersect( self::BUTTONS, $classes ) && ( $button = $this->button( $node ) ) ) {
			return $button;
		}
		if ( preg_match( '/^h([1-6])$/D', $tag, $match ) ) {
			$text = trim( $node->textContent );
			if ( $node->getElementsByTagName( '*' )->length > 0 || str_contains( $text, '[' ) ) {
				return $this->html( $this->markup( $node ) );
			}
			return $text === '' ? null : new DEVTB_Component( [ 'type' => 'heading', 'content' => $this->text( $text ),
				'attributes' => [ 'level' => (int) $match[1] ] + $this->anchor( $node ) ] );
		}
		if ( $tag === 'img' ) {
			return $this->image( $node );
		}
		if ( $tag === 'span' && $node->childElementCount === 1 && $node->firstElementChild->tagName === 'img' && trim( $node->textContent ) === '' ) {
			return $this->image( $node->firstElementChild );
		}
		if ( $tag === 'hr' || in_array( 'tve-divider', $classes, true ) ) {
			return new DEVTB_Component( [ 'type' => 'divider' ] );
		}
		if ( $tag === 'p' ) {
			$content = $this->markup( $node );
			return ! $this->anchor( $node ) && ! str_contains( $content, '<img' )
				? new DEVTB_Component( [ 'type' => 'text', 'content' => $content ] ) : $this->html( $content );
		}
		if ( in_array( $tag, self::RAW, true ) || $tag === 'input' ||
			( in_array( 'tve_image_caption', $classes, true ) && ( $node->getElementsByTagName( 'a' )->length || $node->getElementsByTagName( 'figcaption' )->length ) ) ) {
			return $this->html( $this->markup( $node ) );
		}

		$children = $this->children( $node );
		if ( ! $children ) {
			return $this->anchor( $node ) ? new DEVTB_Component( [ 'type' => 'container', 'attributes' => $this->anchor( $node ) ] ) : null;
		}
		if ( array_intersect( [ 'tcb-flex-col', 'tve_colm' ], $classes ) ) {
			$column = $this->width( $node, $classes );
			return new DEVTB_Component( [ 'type' => 'column', 'children' => $children, 'attributes' => $column ? [ 'column_width' => $column ] : [] ] );
		}

		$attributes = $this->anchor( $node );
		$semantic = match ( true ) {
			in_array( 'tve_lp_header', $classes, true ) => 'header',
			in_array( 'tve_lp_footer', $classes, true ) => 'footer',
			default => Markup::group_tag( $tag ),
		};
		if ( $semantic !== 'div' ) {
			$attributes['_semantic_tag'] = $semantic;
		}
		if ( count( array_filter( $children, static fn( $child ) => $child->type === 'column' ) ) === count( $children ) ) {
			foreach ( $children as $column ) {
				$column->attributes['column_width'] ??= round( 100 / count( $children ), 4 );
			}
			$row = new DEVTB_Component( [ 'type' => 'row', 'children' => $children ] );
			if ( ! $attributes ) {
				return $row;
			}
			$children = [ $row ];
		}
		return new DEVTB_Component( [ 'type' => 'container', 'attributes' => $attributes, 'children' => $children ] );
	}

	private function markup( \DOMNode $node ): string {
		if ( $node instanceof \DOMText ) {
			return $this->text( $node->nodeValue );
		}
		if ( ! $node instanceof \DOMElement || in_array( $node->tagName, self::OMIT, true ) ) {
			return '';
		}
		$tag = $node->tagName;
		if ( $tag === 'input' ) {
			return $this->text( $node->getAttribute( 'placeholder' ) );
		}
		$body = '';
		foreach ( $node->childNodes as $child ) {
			$body .= $this->markup( $child );
		}
		if ( ! in_array( $tag, self::SAFE, true ) ) {
			return $body;
		}

		$attrs = '';
		foreach ( [ 'id', 'title', 'start', 'colspan', 'rowspan', 'scope' ] as $key ) {
			$value = $node->getAttribute( $key );
			if ( $value !== '' ) {
				$attrs .= ' ' . $key . '="' . $this->attribute( $value ) . '"';
			}
		}
		if ( $tag === 'a' ) {
			return '<a' . $attrs . $this->link_attributes( $node ) . '>' . $body . '</a>';
		}
		if ( $tag === 'img' ) {
			[ $src ] = $this->image_source( $node );
			return $src === '' ? '' : '<img' . $attrs . ' class="img-fluid" src="' . $this->attribute( $src )
				. '" alt="' . $this->attribute( $node->getAttribute( 'alt' ) ) . '">';
		}
		if ( $tag === 'details' && $node->hasAttribute( 'open' ) ) {
			$attrs .= ' open';
		}
		return "<$tag$attrs>" . ( in_array( $tag, [ 'br', 'hr' ], true ) ? '' : "$body</$tag>" );
	}

	private function image_source( \DOMElement $node ): array {
		$raw = $node->getAttribute( 'src' );
		$embedded = $this->media ? $this->media->localized( $raw ) : '';
		return $embedded === '' ? [ Markup::url( $raw ), false ] : [ $embedded, true ];
	}

	private function image( \DOMElement $node ): ?DEVTB_Component {
		[ $url, $embedded ] = $this->image_source( $node );
		if ( $url === '' ) {
			return null;
		}
		$attributes = [ 'image_url' => $url, 'alt_text' => $node->getAttribute( 'alt' ) ];
		if ( $embedded ) {
			$attributes['_site_raster_media'] = true;
		}
		return new DEVTB_Component( [ 'type' => 'image', 'attributes' => $attributes ] );
	}

	private function button( \DOMElement $node ): ?DEVTB_Component {
		$links = $node->getElementsByTagName( 'a' );
		if ( $links->length !== 1 ) {
			return null;
		}
		$link = $links->item( 0 );
		$href = Markup::url( $link->getAttribute( 'href' ) );
		$text = trim( $link->textContent );
		if ( $link->getElementsByTagName( 'img' )->length || $text === '' || $link->getAttribute( 'target' ) === '_blank' || $this->anchor( $link ) ) {
			return $this->html( $this->markup( $link ) );
		}
		return new DEVTB_Component( [
			'type' => $href === '' ? 'text' : 'button', 'attributes' => $href === '' ? [] : [ 'url' => $href ], 'content' => $this->text( $text ),
		] );
	}

	private function link_attributes( \DOMElement $node ): string {
		$url = Markup::url( $node->getAttribute( 'href' ) );
		if ( $url === '' ) {
			return '';
		}
		return ' href="' . $this->attribute( $url ) . '"' . ( $node->getAttribute( 'target' ) === '_blank' ? ' target="_blank" rel="noopener"' : '' );
	}

	private function width( \DOMElement $node, array $classes ): float {
		$style = $node->getAttribute( 'style' );
		if ( preg_match( '/(?:^|;)\s*(?:width|flex-basis|--tcb-col-width)\s*:\s*(\d+(?:\.\d+)?)\s*%/i', $style, $match )
			&& (float) $match[1] > 0 && (float) $match[1] <= 100 ) {
			return (float) $match[1];
		}
		return (float) ( array_values( array_intersect_key( self::LEGACY_WIDTHS, array_flip( $classes ) ) )[0] ?? 0 );
	}

	private function classes( \DOMElement $node ): array {
		return preg_split( '/\s+/', $node->getAttribute( 'class' ), -1, PREG_SPLIT_NO_EMPTY );
	}

	private function anchor( \DOMElement $node ): array {
		$id = $node->getAttribute( 'id' );
		return preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $id ) ? [ '_element_id' => $id ] : [];
	}

	private function text( string $value ): string {
		return str_replace( '[', '&#91;', esc_html( $value ) );
	}

	private function attribute( string $value ): string {
		return str_replace( '[', '&#91;', esc_attr( $value ) );
	}

	private function html( string $body ): ?DEVTB_Component {
		return $body === '' ? null : new DEVTB_Component( [ 'type' => 'html', 'content' => $body ] );
	}

	private function inspect( \DOMElement $node ): void {
		$classes = $this->classes( $node );
		if ( in_array( $node->tagName, [ 'script', 'iframe', 'object', 'embed' ], true ) ) {
			$this->review( 'custom-code', 'Review and reconnect source scripts or embeds.' );
		}
		if ( $node->tagName === 'form' || array_intersect( [ 'thrv_lead_generation', 'thrv_lead_generation_container' ], $classes ) ) {
			$this->review( 'lead-form', 'Recreate the Thrive form and submission routing.' );
		}
		if ( array_intersect( [ 'thrv_social', 'thrv_countdown_timer', 'thrv_post_grid', 'thrv_custom_menu', 'tcb-post-list' ], $classes ) ) {
			$this->review( 'builder-widget', 'Reconnect this Thrive widget on the destination.' );
		}
		if ( $node->hasAttribute( 'data-tcb-events' ) ) {
			$this->review( 'element-event', 'Recreate Thrive click or display actions.' );
		}
		if ( $node->hasAttribute( 'data-tcb-conditional-display' ) || $node->hasAttribute( 'data-tcb-visibility' ) ) {
			$this->review( 'conditional-display', 'Review the destination display conditions.' );
		}
	}

	private function review( string $type, string $reason ): void {
		$this->rebuild[$type] ??= [ 'type' => $type, 'count' => 0, 'reason' => $reason ];
		++$this->rebuild[$type]['count'];
	}
}
