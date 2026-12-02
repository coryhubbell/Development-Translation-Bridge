<?php
/**
 * Read Bricks template documents and Global Export ZIPs.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup as Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Archive;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Media;

final class DEVTB_Bricks_Site {
	private const GROUPS = [ 'nav-nested', 'dropdown', 'accordion-nested', 'tabs-nested', 'toggle' ];
	private const TEXT = [ 'text', 'text-basic', 'text-link', 'rich-text' ];
	private const REBUILD = [
		'form' => 'Rebuild submission, delivery, and form actions.',
		'nav-menu' => 'Reconnect the WordPress menu.',
		'nav-nested' => 'Rebuild menu interactions.',
		'dropdown' => 'Rebuild dropdown interactions.',
		'toggle' => 'Rebuild toggle interactions.',
		'accordion-nested' => 'Rebuild accordion interactions.',
		'tabs-nested' => 'Rebuild tab interactions.',
		'code' => 'Review and rebuild custom code.',
		'shortcode' => 'Reconnect the plugin shortcode provider.',
	];
	private int $budget = 30000;
	private DEVTB_Bricks_Parser $parser;

	public function __construct() {
		$this->parser = new DEVTB_Bricks_Parser();
	}

	public static function elements( array $record ): array {
		foreach ( [ 'content', 'elements', 'header', 'footer' ] as $key ) {
			if ( is_array( $record[$key] ?? null ) && array_is_list( $record[$key] ) ) {
				return $record[$key];
			}
		}
		return array_is_list( $record ) ? $record : [];
	}

	public function template( array $data, string $member ): array {
		$dependencies = [];
		foreach ( [ 'global_classes', 'global_variables', 'components' ] as $kind ) {
			$values = Site::object( $data[$kind] ?? null );
			if ( $values ) {
				$dependencies[] = self::dependency( $kind, count( $values ), [ $member ] );
			}
		}
		return $this->result( 'template-json', Site::text( $data['bricksVersion'] ?? '' ), [ $this->page( $data, $member, [] ) ], $dependencies, [] );
	}

	public function archive( string $content ): array {
		return DEVTB_Site_Archive::read( $content, 'Bricks', $this->read_archive(...) );
	}

	private function read_archive( DEVTB_Site_Archive $archive, ?array $routes = null ): array {
		if ( ! $archive->has( 'manifest.json' ) ) {
			$nested = array_values( array_filter( $archive->names(), static fn( $name ) => str_ends_with( $name, '.bricks.zip' ) ) );
			if ( $routes === null && count( $nested ) === 1 ) {
				$mapped = $archive->has( 'routes.csv' ) ? $this->routes( $archive->text( 'routes.csv' ) ) : [];
				$zip = $archive->bytes( $nested[0], Site::MAX_INPUT );
				if ( $zip === null ) {
					throw new \InvalidArgumentException( 'The nested Bricks export could not be read within the size limit.' );
				}
				return DEVTB_Site_Archive::read( $zip, 'Bricks', fn( $inner ) => $this->read_archive( $inner, $mapped ) );
			}
			$names = array_filter( $archive->names(), static fn( $name ) => str_ends_with( strtolower( $name ), '.json' ) && ! str_starts_with( $name, '__MACOSX/' ) );
			if ( ! $names || count( $names ) > Site::MAX_DOCUMENTS ) {
				throw new \InvalidArgumentException( 'Expected a Bricks ZIP containing between 1 and 150 template JSON files.' );
			}
			sort( $names, SORT_STRING );
			$pages = array_map( fn( $name ) => $this->page( $archive->json( $name ), $name, $routes ?? [] ), $names );
			return $this->result( 'template-zip', '', $pages, [], [] );
		}

		$manifest = $archive->json( 'manifest.json' );
		if ( ( $manifest['schema'] ?? null ) !== 'bricks/unified-global-transfer' || ( $manifest['version'] ?? null ) !== 1 ) {
			throw new \InvalidArgumentException( 'Unsupported Bricks Global Export manifest.' );
		}
		$known = $dependencies = $issues = [];
		$types = Site::object( $manifest['types'] ?? null );
		foreach ( $types as $kind => $group ) {
			$items = $group['items'] ?? null;
			if ( ! is_array( $items ) || ! array_is_list( $items ) || count( array_filter( $items, 'is_array' ) ) !== count( $items ) ) {
				throw new \InvalidArgumentException( 'Invalid Bricks Global Export data type.' );
			}
			$paths = [];
			foreach ( $items as $item ) {
				$id = Site::text( $item['id'] ?? '' );
				if ( $id !== '' ) {
					$known[$kind][$id] = true;
				}
				if ( is_string( $item['path'] ?? null ) ) {
					$paths[$item['path']] = true;
				}
			}
			if ( $kind !== 'templates' ) {
				$files = array_keys( $paths );
				sort( $files, SORT_STRING );
				$dependencies[] = self::dependency( (string) $kind, count( $items ), $files );
			}
		}
		$templates = $types['templates']['items'] ?? [];
		if ( ! $templates || count( $templates ) > Site::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'The Bricks Global Export must contain between 1 and 150 templates.' );
		}
		if ( $routes === null && $archive->has( 'routes.csv' ) ) {
			$routes = $this->routes( $archive->text( 'routes.csv' ) );
		}
		$pages = [];
		foreach ( $templates as $item ) {
			$member = Site::text( $item['path'] ?? '' );
			if ( ! $archive->has( $member ) ) {
				throw new \InvalidArgumentException( 'The Bricks manifest references a missing template.' );
			}
			$page = $this->page( $archive->json( $member ), $member, $routes ?? [], $item );
			foreach ( Site::object( $item['requires'] ?? null ) as $kind => $refs ) {
				$missing = [];
				foreach ( Site::object( $refs ) as $ref ) {
					$id = Site::text( $ref['id'] ?? '' );
					if ( $id !== '' && ! isset( $known[$kind][$id] ) ) {
						$missing[$id] = true;
					}
				}
				if ( $missing ) {
					$issues[] = [ 'type' => (string) $kind, 'page' => $page['id'], 'missing' => array_map( 'strval', array_keys( $missing ) ),
						'reason' => 'Supply the Bricks dependencies referenced by this template.' ];
				}
			}
			$pages[] = $page;
		}
		if ( ! $routes ) {
			$this->infer_routes( $pages, $issues );
		}
		return $this->result( 'global-zip', Site::text( $manifest['site']['bricksVersion'] ?? '' ), $pages, $dependencies, $issues );
	}

	private static function dependency( string $type, int $count, array $files ): array {
		return [ 'type' => $type, 'count' => $count, 'files' => $files, 'status' => 'review',
			'reason' => 'Review shared Bricks data on the destination.' ];
	}

	private function routes( string $csv ): array {
		$stream = fopen( 'php://temp', 'w+' );
		try {
			fwrite( $stream, $csv );
			rewind( $stream );
			$headers = fgetcsv( $stream, 0, ',', '"', '' ) ?: [];
			$title = array_search( 'Template', $headers, true );
			$path = array_search( 'Path', $headers, true );
			if ( $title === false || $path === false ) {
				return [];
			}
			$routes = [];
			while ( ( $row = fgetcsv( $stream, 0, ',', '"', '' ) ) !== false ) {
				$name = $row[$title] ?? '';
				$route = $row[$path] ?? '';
				if ( $name !== '' && preg_match( '~^/(?!/)[a-z0-9_/%.-]*$~iD', $route ) &&
					! preg_match( '~(?:^|/)\.{1,2}(?:/|$)~', $route ) ) {
					$routes[$name] = rtrim( $route, '/' ) . '/';
				}
			}
			return $routes;
		} finally {
			fclose( $stream );
		}
	}

	private function infer_routes( array &$pages, array &$issues ): void {
		$homes = array_values( array_filter( $pages, static fn( $page ) => $page['kind'] === 'content' && str_ends_with( $page['route'], '-home/' ) ) );
		if ( count( $homes ) !== 1 ) {
			return;
		}
		$prefix = substr( $homes[0]['route'], 0, -strlen( 'home/' ) );
		foreach ( $pages as &$page ) {
			if ( ! in_array( $page['kind'], [ 'header', 'footer' ], true ) && str_starts_with( $page['route'], $prefix ) ) {
				$suffix = substr( $page['route'], strlen( $prefix ) );
				$page['route'] = $suffix === 'home/' ? '/' : '/' . $suffix;
			}
		}
		unset( $page );
		$issues[] = [ 'type' => 'inferred_routes', 'reason' => 'Routes inferred from exported template names.' ];
	}

	private function page( array $data, string $member, array $routes, array $item = [] ): array {
		$title = Site::text( $data['title'] ?? '' ) ?: ( Site::text( $item['label'] ?? '' ) ?: pathinfo( $member, PATHINFO_FILENAME ) );
		$name = Site::slug( Site::text( $data['name'] ?? '' ) ?: $title ) ?: 'page';
		$kind = Site::text( $data['type'] ?? $item['category'] ?? $data['templateType'] ?? 'content' );
		$id = Site::text( $data['id'] ?? $item['id'] ?? '' ) ?: $name;
		$route = $routes[$title] ?? '/' . $name . '/';
		$elements = self::elements( $data );
		if ( ! $elements ) {
			throw new \InvalidArgumentException( 'No Bricks template elements were found.' );
		}
		$index = $components = $rebuild = [];
		$counts = [ 'headings' => 0, 'links' => 0, 'images' => 0, 'elements' => 0 ];
		foreach ( $elements as $element ) {
			if ( is_array( $element ) ) {
				$key = Site::text( $element['id'] ?? '' );
				if ( $key !== '' && isset( $index[$key] ) ) {
					throw new \InvalidArgumentException( 'The Bricks template contains duplicate element IDs.' );
				}
				if ( $key !== '' ) {
					$index[$key] = $element;
				}
				$this->inventory( $element, $counts, $rebuild );
			}
		}
		$visited = [];
		foreach ( $elements as $element ) {
			if ( is_array( $element ) && in_array( $element['parent'] ?? 0, [ 0, '0', '' ], true ) ) {
				$components[] = $this->node( $element, $index, $visited );
			}
		}
		if ( ! $components || array_diff_key( $index, $visited ) ) {
			throw new \InvalidArgumentException( 'The Bricks template contains elements without a reachable parent.' );
		}
		if ( in_array( $kind, [ 'header', 'footer', 'error' ], true ) ) {
			$rebuild[] = [ 'type' => $kind, 'reason' => 'Assign the converted template on the destination.' ];
		}
		$media = new DEVTB_Site_Media();
		foreach ( $components as $component ) {
			$media->apply( $component );
		}
		return Site::document( $id, $title, $kind, $member, $route, [
			'source_url' => Markup::url( $data['permalink'] ?? '' ), 'components' => $components,
			'source_counts' => $counts, 'rebuild' => $rebuild,
		] );
	}

	private function inventory( array $element, array &$counts, array &$rebuild ): void {
		$name = Site::text( $element['name'] ?? '' );
		$settings = Site::object( $element['settings'] ?? null );
		++$counts['elements'];
		$counts['headings'] += (int) ( $name === 'heading' );
		$counts['links'] += (int) ! empty( $settings['link']['url'] );
		$counts['images'] += (int) ! empty( $settings['image']['url'] );
		foreach ( Site::inventory( Site::text( $settings['text'] ?? $settings['content'] ?? '' ) )['counts'] as $kind => $count ) {
			$counts[$kind] += $count;
		}
		$reasons = isset( self::REBUILD[$name] ) ? [ self::REBUILD[$name] ] : [];
		if ( ! empty( $settings['hasLoop'] ) || ! empty( $settings['query'] ) ) {
			$reasons[] = 'Reconnect the dynamic query.';
		}
		if ( ! empty( $settings['_conditions'] ) || ! empty( $element['conditions'] ) ) {
			$reasons[] = 'Reconfigure display conditions.';
		}
		if ( $name === '' ) {
			$reasons[] = 'Resolve the Bricks component instance and properties.';
		}
		foreach ( $reasons as $reason ) {
			$rebuild[] = [ 'type' => $name ?: 'component', 'element' => Site::text( $element['id'] ?? '' ), 'reason' => $reason ];
		}
		foreach ( Site::object( $element['children'] ?? null ) as $child ) {
			if ( is_array( $child ) ) {
				$this->inventory( $child, $counts, $rebuild );
			}
		}
	}

	private function node( array $element, array $index, array &$visited, int $depth = 0 ): DEVTB_Component {
		$id = Site::text( $element['id'] ?? '' );
		if ( $depth > 100 || --$this->budget < 0 || ( $id !== '' && isset( $visited[$id] ) ) ) {
			throw new \InvalidArgumentException( 'The Bricks element tree contains a repeated reference or exceeds the supported size.' );
		}
		if ( $id !== '' ) {
			$visited[$id] = true;
		}
		$name = Site::text( $element['name'] ?? '' );
		$settings = Site::object( $element['settings'] ?? null );
		$children = [];
		foreach ( Site::object( $element['children'] ?? null ) as $ref ) {
			$child = is_array( $ref ) ? $ref : ( $index[Site::text( $ref )] ?? null );
			if ( ! is_array( $child ) ) {
				throw new \InvalidArgumentException( 'The Bricks element tree references a missing child.' );
			}
			$children[] = $this->node( $child, $index, $visited, $depth + 1 );
		}

		$text = Site::text( $settings['text'] ?? $settings['content'] ?? '' );
		$url = Markup::url( $settings['link']['url'] ?? '' );
		if ( in_array( $name, self::GROUPS, true ) || $name === '' ) {
			if ( $text !== '' ) {
				array_unshift( $children, new DEVTB_Component( [ 'type' => 'text', 'content' => Markup::link( $text, $url ) ] ) );
			}
			return new DEVTB_Component( [ 'type' => 'container', 'children' => $children ] );
		}
		if ( in_array( $name, [ 'code', 'shortcode', 'form', 'nav-menu' ], true ) ) {
			$markup = match ( $name ) {
				'form' => $this->form( $settings ),
				'nav-menu' => '<p>Bricks menu needs destination setup.</p>',
				default => '<pre>' . esc_html( Site::text( $settings[$name] ?? '' ) ) . '</pre>',
			};
			$component = new DEVTB_Component( [ 'type' => 'html', 'content' => $markup ] );
		} elseif ( in_array( $name, self::TEXT, true ) ) {
			$component = new DEVTB_Component( [ 'type' => 'text', 'content' => Markup::link( $text, $url, ! empty( $settings['link']['newTab'] ) ) ] );
		} else {
			foreach ( [ 'content', 'text', 'title', 'description' ] as $field ) {
				if ( isset( $settings[$field] ) ) {
					$settings[$field] = Site::text( $settings[$field] );
				}
			}
			$component = $this->parser->parse_element( [ 'name' => $name === 'logo' ? 'image' : $name, 'settings' => $settings ] );
			if ( $component->type === 'unknown' ) {
				$component->type = 'text';
			}
			if ( $name === 'heading' ) {
				$component->content = html_entity_decode( strip_tags( preg_replace( '~<br\s*/?>~i', ' ', $text ) ), ENT_QUOTES | ENT_HTML5, 'UTF-8' );
			}
			if ( $component->type === 'image' ) {
				$component->attributes['alt_text'] = Site::text( $settings['altText'] ?? $settings['image']['alt'] ?? $settings['alt'] ?? '' );
			}
		}
		$anchor = Site::text( $settings['_cssId'] ?? '' );
		if ( preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $anchor ) && in_array( $component->type, [ 'heading', 'container' ], true ) ) {
			$component->attributes['_element_id'] = $anchor;
		}
		if ( $children && ! in_array( $component->type, [ 'container', 'row', 'column' ], true ) ) {
			return new DEVTB_Component( [ 'type' => 'container', 'children' => [ $component, ...$children ] ] );
		}
		$component->children = $children;
		return $component;
	}

	private function form( array $settings ): string {
		$labels = '';
		foreach ( Site::object( $settings['fields'] ?? null ) as $field ) {
			$label = Site::text( $field['label'] ?? '' );
			if ( $label !== '' && empty( $field['isHoneypot'] ) ) {
				$labels .= '<li>' . esc_html( $label ) . '</li>';
			}
		}
		$submit = Site::text( $settings['submitButtonText'] ?? '' );
		return '<p>Bricks form requires manual setup.</p>' . ( $labels ? '<ul>' . $labels . '</ul>' : '' )
			. ( $submit ? '<p>Submit button: ' . esc_html( $submit ) . '</p>' : '' );
	}

	private function result( string $format, string $version, array $pages, array $dependencies, array $issues ): array {
		return [ 'source' => [ 'framework' => 'bricks', 'format' => $format, 'version' => $version ?: null ],
			'pages' => $pages, 'assets' => [], 'dependencies' => $dependencies, 'issues' => $issues ];
	}
}
