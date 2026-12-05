<?php
/**
 * Read Divi 5 Theme Builder layouts and assignment previews in PHP.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Block_Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_JSON_Helper as JSON;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Media;

final class DEVTB_Divi_Theme_Site {
	private const SLOTS = [ 'header', 'body', 'footer' ];
	private const ASSIGNMENTS = [
		'singular:post_type:post:all' => 'single-post', 'singular:post_type:page:all' => 'page',
		'archive:taxonomy:category:all' => 'category', 'archive:user:all' => 'author', 'search' => 'search', '404' => '404',
	];
	private const STATIC = [ 'placeholder', 'section', 'row', 'column', 'group', 'heading', 'button', 'image', 'text' ];
	private const DYNAMIC = [ 'post-title', 'post-content', 'menu', 'dynamic-heading', 'featured-image' ];
	private array $library = [];
	private array $presets = [];
	private array $values = [];
	private array $versions = [];
	private int $budget = 30000;
	private DEVTB_Site_Media $media;
	private DEVTB_DIVI5_Parser $parser;

	public function read( array $export, array $companion ): array {
		$records = Site::object( $export['layouts'] ?? null );
		$templates = $export['templates'] ?? null;
		if ( ! $records || ! is_array( $templates ) || ! array_is_list( $templates ) || ! $templates ) {
			throw new \InvalidArgumentException( 'Divi Theme Builder exports require layouts and template assignments.' );
		}
		if ( count( $records ) + count( $templates ) > Site::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'The Divi export contains more than 150 layouts and assignments.' );
		}
		$this->parser = new DEVTB_DIVI5_Parser();
		$this->media = new DEVTB_Site_Media();
		$this->values = DEVTB_Divi_Theme_Design::values( $export ) + DEVTB_Divi_Theme_Design::values( $companion );
		$this->presets = DEVTB_Divi_Theme_Design::merge( Site::object( $companion['presets'] ?? null ), Site::object( $export['presets'] ?? null ) );
		$components = [];
		$issues = [];
		foreach ( [ $companion, $export, ...array_values( $records ) ] as $source ) {
			$source = Site::object( $source );
			$components = array_replace( $components, self::component_records( $source['components'] ?? null ) );
			foreach ( Site::object( $source['images'] ?? null ) as $url => $image ) {
				$encoded = Site::object( $image )['encoded'] ?? '';
				if ( ! is_string( $encoded ) || $encoded === '' ) {
					continue;
				}
				$bytes = strlen( $encoded ) <= 2796204 ? base64_decode( $encoded, true ) : false;
				if ( ! is_string( $bytes ) || ! $this->media->add( (string) $url, $bytes ) ) {
					$issues[] = [ 'type' => 'divi-media', 'source' => (string) $url, 'reason' => 'Review the unsupported or oversized bundled image.' ];
				}
			}
		}
		$companion_components = Site::object( $companion['components'] ?? null ) ?: Site::object( $companion['data'] ?? null );
		$components = array_replace( $components, self::component_records( $companion_components ) );
		foreach ( $components as $id => $item ) {
			$markup = self::layout_markup( $item, (string) $id );
			$content = Site::object( $item )['content'] ?? null;
			if ( $markup === '' && is_string( $content ) ) {
				$markup = $content;
			}
			if ( $markup !== '' ) {
				$this->library[$id] = self::blocks( $markup );
			}
		}

		$layouts = $dependencies = [];
		foreach ( $records as $id => $record ) {
			if ( ! ctype_digit( (string) $id ) ) {
				throw new \InvalidArgumentException( 'The Divi export contains an invalid layout ID.' );
			}
			$layouts[$id] = $this->layout( (string) $id, $record, $dependencies );
		}
		[ $assignments, $wp ] = $this->assignments( $templates, $layouts, $issues );
		$pages = array_values( $layouts );
		foreach ( $assignments as $assignment ) {
			$pages[] = $this->preview( $assignment, $assignments, $layouts );
		}
		if ( $this->versions ) {
			$dependencies[] = [ 'type' => 'divi-builder-versions', 'values' => array_map( 'strval', array_keys( $this->versions ) ) ];
		}
		return [
			'source' => [ 'framework' => 'divi-5', 'format' => 'theme-builder', 'version' => count( $this->versions ) === 1 ? (string) array_key_first( $this->versions ) : null ],
			'pages' => $pages, 'dependencies' => $dependencies, 'issues' => $issues, 'assets' => $this->media->assets(),
			'template_assignments' => $assignments, 'wordpress_templates' => (object) $wp,
		];
	}

	private static function component_records( $value ): array {
		$records = Site::object( $value );
		if ( array_key_exists( 'items', $records ) && array_key_exists( 'order', $records ) ) {
			return Site::object( $records['items'] );
		}
		return $records;
	}

	private static function layout_markup( $record, string $id ): string {
		if ( is_string( $record ) ) {
			return $record;
		}
		$record = Site::object( $record );
		$inside = Site::object( $record['data'] ?? null );
		return isset( $inside[$id] ) ? self::layout_markup( $inside[$id], $id ) : Site::text( $record['post_content'] ?? '' );
	}

	private static function blocks( string $markup ): array {
		return function_exists( 'parse_blocks' ) ? parse_blocks( $markup ) : DEVTB_Block_Markup::parse( $markup );
	}

	private function layout( string $id, $record, array &$dependencies ): array {
		$markup = self::layout_markup( $record, $id );
		if ( $markup === '' ) {
			throw new \InvalidArgumentException( 'A Divi layout is missing its block markup.' );
		}
		$info = [
			'index' => 0, 'rules' => [], 'queries' => [], 'rebuild' => [], 'presets' => [], 'values' => [],
			'missing_presets' => [], 'missing_values' => [], 'components' => [], 'modules' => [],
			'counts' => [ 'headings' => 0, 'links' => 0, 'images' => 0 ],
		];
		$children = $this->nodes( self::blocks( $markup ), $id, $info );
		foreach ( [ 'missing_presets' => 'preset', 'missing_values' => 'variable', 'modules' => 'module' ] as $key => $type ) {
			if ( $info[$key] ) {
				$info['rebuild'][] = [ 'type' => "divi-$type", 'items' => array_map( 'strval', array_keys( $info[$key] ) ),
					'reason' => 'Review missing definitions and source-dependent behavior on the destination.' ];
			}
		}
		$dependencies[] = [
			'type' => 'divi-layout-design', 'id' => $id,
			'presets' => array_map( 'strval', array_keys( $info['presets'] ) ),
			'variables' => array_map( 'strval', array_keys( $info['values'] ) ),
			'components' => (object) $info['components'],
		];
		$type = preg_replace( '/^et_|_layout$/', '', Site::text( Site::object( $record )['post_type'] ?? '' ) );
		$type = in_array( $type, self::SLOTS, true ) ? $type : 'layout';
		return Site::document( $id, ucfirst( $type ) . ' ' . $id, $type, 'Theme Builder JSON', "/divi-layouts/$id/", [
			'components' => $children, 'css' => $info['rules'], 'media_queries' => array_keys( $info['queries'] ),
			'rebuild' => $info['rebuild'], 'source_counts' => $info['counts'], 'layout_only' => true,
			'placement' => [ 'global' => (bool) JSON::get( Site::object( $record ), 'theme_builder.is_global' ) ],
		] );
	}

	private function nodes( array $blocks, string $layout, array &$info, array $active = [], array $slots = [], int $depth = 0 ): array {
		if ( $depth > 100 ) {
			throw new \InvalidArgumentException( 'The Divi layout tree exceeds the supported nesting level.' );
		}
		$result = [];
		foreach ( $blocks as $block ) {
			if ( --$this->budget < 0 ) {
				throw new \InvalidArgumentException( 'The Divi layout exceeds the supported expansion size.' );
			}
			$name = Site::text( $block['blockName'] ?? '' );
			$attrs = Site::object( $block['attrs'] ?? null );
			$children = Site::object( $block['innerBlocks'] ?? null );
			if ( $name === 'divi/global-layout' ) {
				array_push( $result, ...$this->component( $children, $attrs, $layout, $info, $active, $slots, $depth ) );
			} elseif ( $name === 'divi/global-slot' ) {
				$id = Site::text( $attrs['slotId'] ?? '' );
				array_push( $result, ...$this->nodes( $slots[$id] ?? $children, $layout, $info, $active, [], $depth + 1 ) );
			} elseif ( str_starts_with( $name, 'divi/' ) ) {
				$item = $this->module( $block, $name, $attrs, $info, $layout );
				$nested = $this->nodes( $children, $layout, $info, $active, $slots, $depth + 1 );
				if ( $nested && ! in_array( $item->type, [ 'container', 'row', 'column' ], true ) ) {
					$item = new DEVTB_Component( [ 'type' => 'container', 'children' => [ $item, ...$nested ] ] );
				} else {
					$item->children = $nested;
				}
				$result[] = $item;
			} elseif ( $children ) {
				array_push( $result, ...$this->nodes( $children, $layout, $info, $active, $slots, $depth + 1 ) );
			}
		}
		return $result;
	}

	private function component( array $children, array $attrs, string $layout, array &$info, array $active, array $slots, int $depth ): array {
		$id = Site::text( $attrs['globalModule'] ?? '' );
		if ( isset( $active[$id] ) || count( $active ) >= 24 ) {
			$info['rebuild'][] = [ 'type' => 'divi-component', 'id' => $id, 'reason' => 'Review the cyclic or deeply nested component reference.' ];
			return [];
		}
		$active[$id] = true;
		if ( ! isset( $this->library[$id] ) ) {
			$info['rebuild'][] = [ 'type' => 'divi-component', 'id' => $id, 'reason' => 'Supply the Component Manager export. Inline snapshot content is retained when present.' ];
			return $this->nodes( $children, $layout, $info, $active, $slots, $depth + 1 );
		}
		$info['components'][$id] = 1 + ( $info['components'][$id] ?? 0 );
		if ( ! empty( $attrs['localAttrs'] ) || ! empty( $attrs['localAttrOverridePaths'] ) ) {
			$info['rebuild'][] = [ 'type' => 'divi-component-overrides', 'id' => $id, 'reason' => 'Review per-instance attribute overrides.' ];
		}
		$filled = [];
		foreach ( $children as $child ) {
			if ( ( $child['blockName'] ?? '' ) === 'divi/global-slot' ) {
				$filled[Site::text( $child['attrs']['slotId'] ?? '' )] = Site::object( $child['innerBlocks'] ?? null );
			}
		}
		return $this->nodes( $this->library[$id], $layout, $info, $active, $filled, $depth + 1 );
	}

	private function module( array $block, string $name, array $attrs, array &$info, string $layout ): DEVTB_Component {
		$type = substr( $name, 5 );
		$version = Site::text( $attrs['builderVersion'] ?? '' );
		if ( $version !== '' ) {
			$this->versions[$version] = true;
		}
		$attrs = DEVTB_Divi_Theme_Design::presets( $name, $attrs, $this->presets, $info['presets'], $info['missing_presets'] );
		$attrs = DEVTB_Divi_Theme_Design::resolve( $attrs, $this->values, $info['values'], $info['missing_values'] );
		$token = 'devtb-divi-' . $layout . '-' . ++$info['index'];
		$block['attrs'] = $attrs;
		$block['innerBlocks'] = [];
		$item = $this->parser->parse_element( $block );
		if ( ! in_array( $type, self::STATIC, true ) || ! $item ||
			( $type === 'heading' && trim( $item->content ) === '' ) ||
			( $type === 'image' && empty( $item->attributes['image_url'] ) ) ) {
			$dynamic = $type === 'heading' ? 'dynamic-heading' : $type;
			$info['modules'][$dynamic] = true;
			$html = in_array( $dynamic, self::DYNAMIC, true ) ? '<p data-devtb-dynamic="' . esc_attr( $dynamic ) . '">WordPress supplies this content.</p>'
				: '<p>' . esc_html( ucwords( str_replace( '-', ' ', $dynamic ) ) ) . ' needs destination setup.</p>';
			$item = new DEVTB_Component( [ 'type' => 'html', 'content' => $html ] );
		} else {
			$this->count( $type, $item, $info['counts'] );
			$src = Site::text( $item->attributes['image_url'] ?? '' );
			if ( $type === 'image' && preg_match( '~^data:image/(?:png|jpeg|gif|webp|avif);base64,(.+)$~D', $src, $matches ) ) {
				$bytes = strlen( $matches[1] ) <= 2796204 ? base64_decode( $matches[1], true ) : false;
				if ( is_string( $bytes ) && $this->media->add( $src, $bytes ) ) {
					$item->attributes['image_url'] = $src;
				}
			}
			$this->media->apply( $item );
		}
		if ( $type !== 'placeholder' && in_array( $type, self::STATIC, true ) && DEVTB_Divi_Theme_Design::style( $type, $attrs, $token, $info['rules'], $info['queries'] ) ) {
			$item->attributes['_site_style_class'] = $token;
		}
		return $item;
	}

	private function count( string $type, DEVTB_Component $item, array &$counts ): void {
		if ( $type === 'text' ) {
			foreach ( Site::inventory( $item->content )['counts'] as $key => $count ) {
				$counts[$key] += $count;
			}
		}
		$counts['headings'] += (int) ( $type === 'heading' );
		$counts['images'] += (int) ( $type === 'image' );
		$counts['links'] += (int) ( $type === 'button' && ! empty( $item->attributes['url'] ) );
	}

	private function assignments( array $templates, array $layouts, array &$issues ): array {
		$result = $routes = $defaults = $wp = [];
		foreach ( $templates as $index => $raw ) {
			$item = Site::object( $raw );
			$id = (string) ( $index + 1 );
			$title = Site::text( $item['title'] ?? '' ) ?: "Divi Template $id";
			$name = Site::slug( $title ) ?: 'layout';
			$enabled = ( $item['enabled'] ?? true ) !== false;
			$default = ( $item['default'] ?? false ) === true;
			$route = $default && $enabled && ! isset( $routes['/'] ) ? '/' : "/templates/$name/";
			if ( isset( $routes[$route] ) ) {
				$route = "/templates/$name-$id/";
			}
			$routes[$route] = true;
			$slots = [];
			foreach ( self::SLOTS as $area ) {
				$slot = Site::object( $item['layouts'][$area] ?? null );
				$layout = Site::text( $slot['id'] ?? '' );
				$layout = $layout === '0' ? '' : $layout;
				$active = ( $slot['enabled'] ?? true ) !== false;
				$slots[$area] = [ 'id' => $layout, 'enabled' => $active ];
				if ( $active && $layout !== '' && ! isset( $layouts[$layout] ) ) {
					$issues[] = [ 'type' => 'divi-layout', 'id' => $layout, 'reason' => 'An assigned layout is missing from the export.' ];
				}
				if ( $route === '/' && $active && isset( $layouts[$layout] ) ) {
					$defaults[$area] = $layout;
				}
			}
			$result[] = [
				'id' => $id, 'title' => $title, 'route' => $route, 'default' => $default, 'enabled' => $enabled,
				'include' => array_values( array_filter( Site::object( $item['use_on'] ?? null ), 'is_string' ) ),
				'exclude' => array_values( array_filter( Site::object( $item['exclude_from'] ?? null ), 'is_string' ) ), 'layouts' => $slots,
			];
		}
		foreach ( $result as &$assignment ) {
			if ( ! $assignment['enabled'] ) {
				continue;
			}
			$selected = [];
			foreach ( $assignment['layouts'] as $area => $slot ) {
				$layout = $slot['id'] ?: ( $area === 'body' ? '' : ( $defaults[$area] ?? '' ) );
				if ( $slot['enabled'] && isset( $layouts[$layout] ) ) {
					$selected[$area] = $layout;
				}
			}
			$assignment['resolved_layouts'] = $selected;
			$targets = $assignment['default'] ? [ 'index', 'page', 'single' ] : array_map( static fn( $rule ) => self::ASSIGNMENTS[$rule] ?? null, $assignment['include'] );
			if ( $assignment['exclude'] || ! $targets || in_array( null, $targets, true ) ) {
				$issues[] = [ 'type' => 'divi-assignment', 'template' => $assignment['title'], 'reason' => 'Recreate this source condition on the destination.' ];
				continue;
			}
			$assigned = [];
			foreach ( $targets as $target ) {
				if ( isset( $wp[$target] ) && ( $assignment['default'] || ! in_array( $target, [ 'index', 'page', 'single' ], true ) ) ) {
					$issues[] = [ 'type' => 'divi-assignment', 'template' => $assignment['title'], 'reason' => 'Review the conflicting WordPress template assignment.' ];
					continue;
				}
				$assigned[] = $target;
				$wp[$target] = $selected;
			}
			$assignment['wordpress_templates'] = $assigned;
		}
		unset( $assignment );
		return [ $result, $wp ];
	}

	private function preview( array $assignment, array $assignments, array $layouts ): array {
		$components = [ new DEVTB_Component( [ 'type' => 'heading', 'content' => $assignment['title'], 'attributes' => [ 'level' => 1 ] ] ) ];
		$counts = $css = $queries = $rebuild = [];
		foreach ( $assignment['resolved_layouts'] ?? [] as $id ) {
			$part = $layouts[$id];
			array_push( $components, ...$part['components'] );
			array_push( $css, ...$part['css'] );
			array_push( $queries, ...$part['media_queries'] );
			array_push( $rebuild, ...$part['rebuild'] );
			foreach ( $part['source_counts'] as $kind => $count ) {
				$counts[$kind] = $count + ( $counts[$kind] ?? 0 );
			}
		}
		if ( $assignment['route'] === '/' ) {
			$links = '';
			foreach ( $assignments as $item ) {
				if ( $item['route'] !== '/' ) {
					$links .= '<li><a href="' . esc_attr( $item['route'] ) . '">' . esc_html( $item['title'] ) . '</a></li>';
				}
			}
			if ( $links !== '' ) {
				$components[] = new DEVTB_Component( [ 'type' => 'html', 'content' => '<nav aria-label="Template previews"><ul>' . $links . '</ul></nav>' ] );
			}
		}
		return Site::document( 'template-' . $assignment['id'], $assignment['title'], 'page', 'Theme Builder JSON', $assignment['route'], [
			'components' => $components, 'source_counts' => $counts, 'css' => $css,
			'media_queries' => array_values( array_unique( $queries ) ), 'rebuild' => $rebuild, 'placement' => $assignment,
		] );
	}
}
