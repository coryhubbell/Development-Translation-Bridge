<?php
/**
 * Convert Beaver layout nodes to portable components and account for source content.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup as Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Media;

final class DEVTB_Beaver_Layout {
	private const STATIC_MODULES = [ 'heading', 'rich-text', 'photo', 'button', 'html', 'separator' ];
	private const BUILDER_SHORTCODE = '~\[/?(?:wpbb(?:-if)?|fl_builder_insert_layout)\b[^\]]*\]~i';
	private const STRUCTURE = [ 'row' => 'container', 'column-group' => 'row', 'column' => 'column' ];
	private int $remaining = 30000;

	public static function fields( $data ): array {
		return $data instanceof \stdClass ? (array) $data : Site::object( $data );
	}

	public static function nodes( $data ): array {
		return array_filter( array_map( self::fields(...), self::fields( $data ) ),
			static fn( $node ) => Site::text( $node['node'] ?? '' ) !== '' );
	}

	public function convert( array $nodes, array $attachments ): array {
		$this->remaining -= count( $nodes );
		if ( ! $nodes || $this->remaining < 0 ) {
			throw new \InvalidArgumentException( 'The Beaver layout is empty or exceeds the supported node count.' );
		}
		$indexed = $by_parent = $rebuild = $visited = [];
		$counts = [ 'headings' => 0, 'links' => 0, 'images' => 0 ];
		foreach ( $nodes as $node ) {
			$id = Site::text( $node['node'] );
			if ( isset( $indexed[$id] ) ) {
				throw new \InvalidArgumentException( 'The Beaver layout contains duplicate node IDs.' );
			}
			$indexed[$id] = true;
			$parent = Site::text( $node['parent'] ?? '' );
			$by_parent[$parent][] = $node;
		}
		foreach ( $by_parent as &$siblings ) {
			usort( $siblings, static fn( $a, $b ) => (float) Site::text( $a['position'] ?? 0 ) <=> (float) Site::text( $b['position'] ?? 0 ) );
		}
		unset( $siblings );
		$components = [];
		$media = new DEVTB_Site_Media();
		foreach ( $by_parent[''] ?? [] as $root ) {
			$component = $this->node( $root, $by_parent, $visited, $attachments, $counts, $rebuild, 0 );
			$media->apply( $component );
			$components[] = $component;
		}
		if ( count( $visited ) !== count( $nodes ) ) {
			throw new \InvalidArgumentException( 'The Beaver layout contains nodes without a reachable parent.' );
		}
		return [ $components, $counts, $rebuild ];
	}

	private function node( array $node, array $by_parent, array &$visited, array $attachments, array &$counts, array &$rebuild, int $depth ): DEVTB_Component {
		$id = Site::text( $node['node'] );
		if ( $depth > 100 || isset( $visited[$id] ) ) {
			throw new \InvalidArgumentException( 'The Beaver node tree contains a cycle or exceeds the nesting limit.' );
		}
		$visited[$id] = true;
		$type = Site::text( $node['type'] ?? '' );
		$fields = self::fields( $node['settings'] ?? null );
		$module = Site::text( $fields['type'] ?? '' ) ?: $type;
		$structure = self::STRUCTURE[$type] ?? ( $module === 'box' ? 'container' : '' );
		if ( $structure === '' || $module === 'box' ) {
			$this->inventory( $module, $id, $fields, $attachments, $counts, $rebuild );
		}
		$this->dependencies( $node, $id, $fields, $rebuild );

		if ( $structure !== '' ) {
			$attributes = [];
			$width = Site::text( $fields['size'] ?? '' );
			if ( $type === 'column' && is_numeric( $width ) && $width > 0 && $width < 100 ) {
				$attributes['column_width'] = (float) $width;
			}
			$anchor = Site::text( $fields['id'] ?? '' );
			if ( $structure === 'container' && preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $anchor ) ) {
				$attributes['_element_id'] = $anchor;
			}
			$component = new DEVTB_Component( [ 'type' => $structure, 'attributes' => $attributes ] );
		} else {
			$component = $this->module( $module, $fields );
		}
		$children = [];
		foreach ( $by_parent[$id] ?? [] as $child ) {
			$children[] = $this->node( $child, $by_parent, $visited, $attachments, $counts, $rebuild, $depth + 1 );
		}
		if ( $children && $structure === '' ) {
			return new DEVTB_Component( [ 'type' => 'container', 'children' => [ $component, ...$children ] ] );
		}
		$component->children = $children;
		return $component;
	}

	private function inventory( string $module, string $id, array &$fields, array $attachments, array &$counts, array &$rebuild ): void {
		if ( ! in_array( $module, self::STATIC_MODULES, true ) ) {
			$rebuild[] = [ 'type' => $module ?: 'module', 'node' => $id,
				'reason' => $module === 'box' ? 'Review Box layout and responsive styling.' : 'Rebuild this Beaver module.' ];
		}
		if ( $module === 'photo' ) {
			$attachment = $attachments[Site::text( $fields['photo'] ?? '' )] ?? [];
			$src = Site::text( $fields['photo_src'] ?? '' );
			$url = Site::text( $fields['photo_url'] ?? '' );
			$fields['photo_src'] = ( ( $fields['photo_source'] ?? '' ) === 'url' ? ( $url ?: $src ) : ( $src ?: $url ) )
				?: ( $attachment['url'] ?? '' );
			$fields['alt'] = Site::text( $fields['alt'] ?? '' ) ?: ( $attachment['alt'] ?? '' );
			$counts['images'] += (int) ( $fields['photo_src'] !== '' || ! empty( $fields['photo'] ) );
			$counts['links'] += (int) ! empty( $fields['link_url'] );
			if ( Markup::url( $fields['photo_src'] ) === '' ) {
				$rebuild[] = [ 'type' => 'media', 'node' => $id, 'reason' => 'Resolve the Beaver photo URL.' ];
			}
		}
		$counts['headings'] += (int) ( $module === 'heading' && ! empty( $fields['heading'] ) );
		$counts['links'] += (int) ( in_array( $module, [ 'heading', 'button' ], true ) && ! empty( $fields['link'] ) );
		$markup_key = [ 'html' => 'html', 'rich-text' => 'text', 'icon' => 'text' ][$module] ?? '';
		foreach ( Site::inventory( Site::text( $fields[$markup_key] ?? '' ) )['counts'] as $kind => $count ) {
			$counts[$kind] += $count;
		}
		if ( $markup_key !== '' && Markup::has_active_markup( Site::text( $fields[$markup_key] ?? '' ) ) ) {
			$rebuild[] = [ 'type' => 'custom-html', 'node' => $id, 'reason' => 'Review active markup preserved as escaped source.' ];
		}
	}

	private function dependencies( array $node, string $id, array &$fields, array &$rebuild ): void {
		$connections = array_filter( self::fields( $fields['connections'] ?? null ) );
		$shortcodes = [];
		foreach ( $fields as $name => &$value ) {
			if ( is_string( $value ) && preg_match_all( self::BUILDER_SHORTCODE, $value, $matched ) ) {
				array_push( $shortcodes, ...$matched[0] );
				$value = in_array( $name, [ 'link', 'link_url', 'photo_url', 'photo_src' ], true )
					? '' : preg_replace( self::BUILDER_SHORTCODE, '(Beaver dynamic field)', $value );
			}
		}
		unset( $value );
		if ( $connections || $shortcodes ) {
			$rebuild[] = [ 'type' => 'dynamic-fields', 'node' => $id, 'connections' => (object) $connections,
				'shortcodes' => array_values( array_unique( $shortcodes ) ), 'reason' => 'Reconnect Beaver field sources.' ];
		}
		foreach ( [ 'css' => 'bb_css_code', 'js' => 'bb_js_code' ] as $type => $key ) {
			if ( ! empty( $fields[$key] ) ) {
				$rebuild[] = [ 'type' => $type, 'node' => $id, 'reason' => 'Review the node’s custom ' . strtoupper( $type ) . '.' ];
			}
		}
		if ( ! in_array( $fields['visibility_logic'] ?? null, [ null, '', [], '[]' ], true )
			&& ( ! is_object( $fields['visibility_logic'] ) || (array) $fields['visibility_logic'] ) ) {
			$rebuild[] = [ 'type' => 'visibility', 'node' => $id, 'reason' => 'Recreate the node’s visibility rules.' ];
		}
		if ( ! empty( $node['template_root_node'] ) || ( ! empty( $node['global'] ) && empty( $node['parent'] ) ) ) {
			$rebuild[] = [ 'type' => 'global-template', 'node' => $id, 'source_id' => $node['template_id'] ?? null,
				'reason' => 'Reconnect this shared template.' ];
		}
	}

	private function module( string $module, array $fields ): DEVTB_Component {
		$text = Site::text( $fields['text'] ?? '' );
		$url = Markup::url( $fields['link'] ?? '' );
		$target = ( $fields['link_target'] ?? '' ) === '_blank';
		$attributes = [];
		switch ( $module ) {
			case 'heading':
				$text = html_entity_decode( strip_tags( preg_replace( '~<br\s*/?>~i', ' ', Site::text( $fields['heading'] ?? '' ) ) ), ENT_QUOTES | ENT_HTML5, 'UTF-8' );
				if ( trim( $text ) === '' && ! empty( self::fields( $fields['connections'] ?? null )['heading'] ) ) {
					return $this->html( '<p data-devtb-dynamic="beaver-heading">Beaver heading needs destination setup.</p>' );
				}
				$tag = Site::text( $fields['tag'] ?? '' );
				$tag = preg_match( '/^h[1-6]$/D', $tag ) ? $tag : 'h2';
				if ( $url !== '' ) {
					return $this->html( "<$tag>" . Markup::link( esc_html( $text ), $url, $target ) . "</$tag>" );
				}
				$anchor = Site::text( $fields['id'] ?? '' );
				$attributes['level'] = (int) $tag[1];
				if ( preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $anchor ) ) {
					$attributes['_element_id'] = $anchor;
				}
				return new DEVTB_Component( [ 'type' => 'heading', 'content' => $text, 'attributes' => $attributes ] );
			case 'button':
				return new DEVTB_Component( [ 'type' => 'button', 'content' => $text,
					'attributes' => [ 'url' => $url, 'target' => $target ? '_blank' : '' ] ] );
			case 'photo':
				$src = Markup::url( $fields['photo_src'] ?? '' );
				$alt = Site::text( $fields['alt'] ?? '' );
				$link = Markup::url( $fields['link_url'] ?? '' );
				if ( $src === '' ) {
					return $this->html( '<p>Beaver photo URL needs destination setup.</p>' );
				}
				if ( $link !== '' ) {
					$image = '<img class="img-fluid" src="' . esc_attr( $src ) . '" alt="' . esc_attr( $alt ) . '">';
					return $this->html( Markup::link( $image, $link, ( $fields['link_url_target'] ?? '' ) === '_blank' ) );
				}
				return new DEVTB_Component( [ 'type' => 'image', 'attributes' => [ 'image_url' => $src, 'alt_text' => $alt ] ] );
			case 'html':
				return $this->rich( Site::text( $fields['html'] ?? '' ), 'html' );
			case 'rich-text':
			case 'icon':
				return $this->rich( $text, 'text' );
			case 'separator':
				return new DEVTB_Component( [ 'type' => 'divider' ] );
		}
		$copy = [];
		foreach ( [ 'heading', 'title', 'text', 'content', 'description' ] as $field ) {
			$value = Site::text( $fields[$field] ?? '' );
			if ( trim( $value ) !== '' ) {
				$copy[] = $value;
			}
		}
		$label = esc_html( ucwords( str_replace( '-', ' ', $module ?: 'module' ) ) );
		return $this->html( '<div class="devtb-unconverted" data-devtb-source="beaver-builder:' . esc_attr( $module ) . '">'
			. ( $copy ? esc_html( implode( ' ', $copy ) ) : '<p>Beaver ' . $label . ' needs destination setup.</p>' ) . '</div>' );
	}

	private function rich( string $markup, string $type ): DEVTB_Component {
		if ( Markup::has_active_markup( $markup ) ) {
			return $this->html( '<pre>' . esc_html( $markup ) . '</pre>' );
		}
		// Preserve source paragraph attributes in HTML when core/paragraph cannot reproduce them.
		if ( preg_match( '~<p\s+[^>]~i', $markup ) ) {
			$type = 'html';
		}
		return new DEVTB_Component( [ 'type' => $type, 'content' => $markup ] );
	}

	private function html( string $markup ): DEVTB_Component {
		return new DEVTB_Component( [ 'type' => 'html', 'content' => $markup ] );
	}
}
