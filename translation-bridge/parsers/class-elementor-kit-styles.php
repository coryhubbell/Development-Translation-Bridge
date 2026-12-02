<?php
/**
 * Compile Elementor kit classes, variables, defaults and breakpoints.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Models\DEVTB_Component;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_CSS as CSS;

final class DEVTB_Elementor_Kit_Styles {
	private const TYPES = [ 'global-color-variable' => 'color', 'global-size-variable' => 'font-size', 'global-font-variable' => 'font-family' ];
	private const BREAKPOINTS = [ 'desktop' => 0, 'mobile' => 767, 'mobile_extra' => 880, 'tablet' => 1024, 'tablet_extra' => 1200, 'laptop' => 1366, 'widescreen' => 2400 ];
	private array $variables = [];
	private array $breakpoints = self::BREAKPOINTS;
	public array $issues = [];
	public array $dependencies = [];

	public function __construct( array $variables, private array $classes, private array $defaults, array $settings ) {
		foreach ( $variables as $id => $item ) {
			$item = Site::object( $item );
			if ( ! $item || ! empty( $item['deleted'] ) || ! empty( $item['deleted_at'] ) ) {
				continue;
			}
			$property = self::TYPES[Site::text( $item['type'] ?? '' )] ?? '';
			$value = CSS::value( $property, self::unwrap( $item['value'] ?? '' ) );
			if ( $value !== '' && self::token( (string) $id ) ) {
				$this->variables[$id] = [ $property, $value ];
			} else {
				$this->issues[] = [ 'type' => 'elementor-variable', 'id' => (string) $id, 'reason' => 'Review the unsupported variable value on the destination.' ];
			}
		}
		foreach ( [ 'variables' => $variables, 'classes' => $classes, 'default-styles' => $defaults ] as $name => $records ) {
			if ( $records ) {
				$this->dependencies[] = [ 'type' => "elementor-$name", 'count' => count( $records ) ];
			}
		}
		foreach ( $this->breakpoints as $name => $default ) {
			$value = $settings["viewport_$name"] ?? null;
			if ( $default && is_int( $value ) && $value > 0 && $value <= 10000 ) {
				$this->breakpoints[$name] = $value;
			}
		}
	}

	public static function unwrap( $value ) {
		return is_array( $value ) && isset( $value['$$type'] ) ? ( $value['value'] ?? null ) : $value;
	}

	private static function token( string $value ): bool {
		return (bool) preg_match( '/^[a-zA-Z][a-zA-Z0-9_-]*$/D', $value );
	}

	public function apply( array $nodes, array $components, string $page_scope ): array {
		$raw = [];
		$this->index( $nodes, $raw );
		$used = $local = $rebuild = $rules = [];
		$this->attach( $components, $raw, $page_scope, $used, $local, $rebuild );
		foreach ( [ 'default' => $this->defaults, 'class' => $this->classes ] as $kind => $records ) {
			foreach ( $records as $id => $definition ) {
				$token = "devtb-el-$kind-$id";
				if ( isset( $used[$token] ) ) {
					$this->variants( $definition, $token, $rules, $rebuild );
				}
			}
		}
		foreach ( $local as $token => $records ) {
			foreach ( $records as $definition ) {
				$this->variants( Site::object( $definition ), $token, $rules, $rebuild );
			}
		}
		$css = $queries = [];
		if ( $rules && $this->variables ) {
			$values = [];
			foreach ( $this->variables as $id => [ , $value ] ) {
				$values["--devtb-el-$id"] = $value;
			}
			$css[] = CSS::rules( ':root', $values );
		}
		$css = array_merge( $css, $rules['desktop'] ?? [] );
		$sorted = $this->breakpoints;
		arsort( $sorted );
		foreach ( $sorted as $name => $width ) {
			if ( $width && ! empty( $rules[$name] ) ) {
				$direction = $name === 'widescreen' ? 'min' : 'max';
				$query = "($direction-width: {$width}px)";
				$queries[] = $query;
				$css[] = '@media ' . $query . ' { ' . implode( ' ', $rules[$name] ) . ' }';
			}
		}
		return [ $css, $queries, $rebuild ];
	}

	private function index( array $nodes, array &$index ): void {
		foreach ( $nodes as $node ) {
			$node = Site::object( $node );
			if ( is_string( $node['id'] ?? null ) ) {
				$index[$node['id']] = $node;
			}
			$this->index( Site::object( $node['elements'] ?? null ), $index );
		}
	}

	private function attach( array $components, array $nodes, string $page_scope, array &$used, array &$local, array &$rebuild ): void {
		foreach ( $components as $component ) {
			$id = Site::text( $component->metadata['elementor4_id'] ?? $component->metadata['elementor_id'] ?? '' );
			$node = $nodes[$id] ?? [];
			$settings = Site::object( $node['settings'] ?? null );
			$anchor = Site::text( self::unwrap( $settings['_element_id'] ?? $settings['css_id'] ?? '' ) );
			if ( self::token( $anchor ) && in_array( $component->type, [ 'heading', 'container' ], true ) ) {
				$component->attributes['_element_id'] = $anchor;
			}
			$kind = DEVTB_Elementor4_Parser::atomic_element_type( $node );
			if ( $kind !== null ) {
				$classes = array_filter( Site::object( self::unwrap( $settings['classes'] ?? null ) ), 'is_string' );
				$styles = Site::object( $node['styles'] ?? null );
				$tag = Site::text( self::unwrap( $settings['tag'] ?? null ) ) ?: ( $kind === 'e-heading' ? 'h2' : 'p' );
				$this->attach_styles( $component, $kind, $tag, $classes, $styles, $page_scope, $id, $used, $local, $rebuild );
			}
			$this->attach( $component->children, $nodes, $page_scope, $used, $local, $rebuild );
		}
	}

	private function attach_styles( DEVTB_Component $component, string $kind, string $tag, array $classes, array $styles,
		string $scope, string $id, array &$used, array &$local, array &$rebuild ): void {
		$has_default = isset( $this->defaults[$tag] );
		if ( ! in_array( $kind, [ 'e-heading', 'e-paragraph', 'e-div-block', 'e-flexbox', 'e-grid' ], true ) ) {
			if ( $classes || $styles ) {
				$rebuild[] = [ 'type' => 'elementor-style', 'element' => $id, 'widget' => $kind, 'reason' => 'Review styles for this widget on the destination.' ];
			}
			return;
		}
		$tokens = [];
		if ( $has_default && ( ( $kind === 'e-heading' && preg_match( '/^h[1-6]$/D', $tag ) ) || ( $kind === 'e-paragraph' && $tag === 'p' ) ) ) {
			$tokens[] = "devtb-el-default-$tag";
		}
		$missing = [];
		foreach ( $classes as $class ) {
			if ( isset( $this->classes[$class] ) ) {
				$tokens[] = "devtb-el-class-$class";
			} else {
				$missing[] = $class;
			}
		}
		if ( $missing ) {
			$rebuild[] = [ 'type' => 'elementor-class', 'element' => $id, 'classes' => array_values( array_unique( $missing ) ), 'reason' => 'Resolve class references missing from the kit.' ];
		}
		$used += array_fill_keys( $tokens, true );
		if ( $styles ) {
			$token = 'devtb-el-local-' . $scope . '-' . ( count( $local ) + 1 );
			$tokens[] = $token;
			$local[$token] = $styles;
		}
		if ( $tokens ) {
			$component->attributes['_site_style_class'] = implode( ' ', array_unique( $tokens ) );
		}
	}

	private function variants( array $definition, string $token, array &$rules, array &$rebuild ): void {
		$omitted = [];
		foreach ( Site::object( $definition['variants'] ?? null ) as $variant ) {
			$variant = Site::object( $variant );
			$meta = Site::object( $variant['meta'] ?? null );
			$breakpoint = Site::text( $meta['breakpoint'] ?? '' ) ?: 'desktop';
			$state = $meta['state'] ?? '';
			if ( ! isset( $this->breakpoints[$breakpoint] ) || ! in_array( $state, [ '', 'hover', 'focus', 'focus-visible', 'active' ], true ) ) {
				$omitted[] = 'unsupported breakpoint or state';
				continue;
			}
			$values = [];
			foreach ( Site::object( $variant['props'] ?? null ) as $property => $raw ) {
				if ( in_array( $property, [ 'padding', 'margin' ], true ) && ( $raw['$$type'] ?? null ) === 'dimensions' ) {
					foreach ( [ 'block-start', 'inline-end', 'block-end', 'inline-start' ] as $side ) {
						if ( isset( $raw['value'][$side] ) ) {
							$value = $this->value( $property, $raw['value'][$side] );
							if ( $value !== '' ) {
								$values["$property-$side"] = $value;
							} else {
								$omitted[] = "$property-$side";
							}
						}
					}
					continue;
				}
				$value = $this->value( (string) $property, $raw );
				if ( $value !== '' ) {
					$values[$property] = $value;
				} else {
					$omitted[] = (string) $property;
				}
			}
			if ( $values ) {
				$selector = '.' . $token . ( $state !== '' ? ":$state" : '' );
				if ( $state === 'hover' ) {
					$selector .= ", .$token:focus-visible";
				}
				$rules[$breakpoint][] = CSS::rules( $selector, $values );
			}
		}
		if ( $omitted ) {
			$rebuild[] = [ 'type' => 'elementor-style', 'id' => $definition['id'] ?? $token, 'properties' => array_values( array_unique( $omitted ) ),
				'reason' => 'Review unsupported style values or variants.' ];
		}
	}

	private function value( string $property, $raw ): string {
		$type = Site::text( $raw['$$type'] ?? '' );
		$value = self::unwrap( $raw );
		if ( isset( self::TYPES[$type] ) ) {
			$id = Site::text( $value );
			$variable = $this->variables[$id][0] ?? '';
			$compatible = ( $variable === 'color' && in_array( $property, CSS::COLORS, true ) )
				|| ( $variable === 'font-size' && in_array( $property, CSS::LENGTHS, true ) );
			return $variable !== '' && ( $variable === $property || $compatible ) ? "var(--devtb-el-$id)" : '';
		}
		if ( is_array( $value ) && isset( $value['size'] ) ) {
			$value = Site::text( $value['size'] ) . Site::text( $value['unit'] ?? '' );
		}
		return CSS::value( $property, $value );
	}
}
