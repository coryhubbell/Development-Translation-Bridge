<?php
/**
 * Resolve Divi portability presets and static design tokens.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Utils\DEVTB_JSON_Helper as JSON;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_CSS as CSS;

final class DEVTB_Divi_Theme_Design {
	private const DEVICES = [ 'desktop' => '', 'tablet' => '(max-width: 980px)', 'phone' => '(max-width: 767px)' ];
	private const FONT = [ 'color' => 'color', 'size' => 'font-size', 'lineHeight' => 'line-height', 'weight' => 'font-weight',
		'family' => 'font-family', 'textAlign' => 'text-align', 'letterSpacing' => 'letter-spacing' ];

	public static function values( array $export ): array {
		$values = [];
		foreach ( Site::object( $export['global_variables'] ?? null ) as $record ) {
			$record = Site::object( $record );
			$id = $record['id'] ?? null;
			$value = $record['value'] ?? null;
			if ( ( $record['status'] ?? 'active' ) === 'active' && is_string( $id ) && ( is_string( $value ) || is_int( $value ) || is_float( $value ) ) ) {
				$values[$id] = (string) $value;
			}
		}
		foreach ( Site::object( $export['global_colors'] ?? null ) as $entry ) {
			if ( ! is_array( $entry ) || ! is_string( $entry[0] ?? null ) ) {
				continue;
			}
			$record = Site::object( $entry[1] ?? null );
			if ( ( $record['status'] ?? 'active' ) === 'active' && is_string( $record['color'] ?? null ) ) {
				$values[$entry[0]] = $record['color'];
			}
		}
		return $values;
	}

	public static function resolve( $value, array $values, array &$used, array &$missing, array $active = [] ) {
		if ( is_array( $value ) ) {
			foreach ( $value as &$child ) {
				$child = self::resolve( $child, $values, $used, $missing, $active );
			}
			return $value;
		}
		if ( ! is_string( $value ) || ! str_starts_with( $value, '$variable(' ) || ! str_ends_with( $value, ')$' ) ) {
			return $value;
		}
		$descriptor = Site::object( json_decode( substr( $value, 10, -2 ), true ) );
		$name = Site::text( JSON::get( $descriptor, 'value.name' ) );
		if ( isset( $values[$name] ) && ! isset( $active[$name] ) && count( $active ) < 20 ) {
			$used[$name] = true;
			return self::resolve( $values[$name], $values, $used, $missing, $active + [ $name => true ] );
		}
		if ( $name === 'home_url' ) {
			return '/';
		}
		$missing[$name ?: 'invalid variable reference'] = true;
		return '';
	}

	public static function merge( array $base, array $overrides ): array {
		foreach ( $overrides as $key => $value ) {
			$base[$key] = is_array( $value ) && ! array_is_list( $value ) && is_array( $base[$key] ?? null )
				? self::merge( $base[$key], $value ) : $value;
		}
		return $base;
	}

	private static function group( array $record, string $name ): ?array {
		if ( is_array( $record[$name] ?? null ) ) {
			return $record[$name];
		}
		foreach ( $record as $child ) {
			if ( is_array( $child ) && ( $found = self::group( $child, $name ) ) !== null ) {
				return $found;
			}
		}
		return null;
	}

	public static function presets( string $name, array $attrs, array $presets, array &$used, array &$missing ): array {
		$module = Site::object( $presets['module'][$name] ?? null );
		$default = Site::text( $module['default'] ?? '' );
		$requests = Site::object( $attrs['modulePreset'] ?? null ) ?: [ $default ];
		$resolved = [];
		foreach ( $requests as $id ) {
			$id = Site::text( $id );
			$id = $id === 'default' ? $default : $id;
			if ( $id === '' ) {
				continue;
			}
			$item = Site::object( $module['items'][$id] ?? null );
			if ( ! $item ) {
				$missing[$id] = true;
				continue;
			}
			$used[$id] = true;
			$resolved = self::merge( $resolved, Site::object( $item['attrs'] ?? null ) ?: Site::object( $item['renderAttrs'] ?? null ) );
		}
		foreach ( Site::object( $attrs['groupPreset'] ?? null ) as $path => $spec ) {
			$spec = Site::object( $spec );
			$options = Site::object( $presets['group'][Site::text( $spec['groupName'] ?? '' )]['items'] ?? null );
			foreach ( Site::object( $spec['presetId'] ?? null ) as $id ) {
				$id = Site::text( $id );
				$item = Site::object( $options[$id] ?? null );
				$key = Site::text( $item['groupId'] ?? '' );
				$group = $key !== '' ? self::group( Site::object( $item['attrs'] ?? null ), $key ) : null;
				if ( $group === null ) {
					$missing[$id] = true;
					continue;
				}
				$target = str_contains( (string) $path, '.' ) ? (string) $path : "module.decoration.$key";
				if ( ! preg_match( '/^[a-zA-Z0-9_-]{1,64}(?:\.[a-zA-Z0-9_-]{1,64}){0,11}$/D', $target ) ) {
					$missing[$id] = true;
					continue;
				}
				$parts = explode( '.', $target );
				$record =& $resolved;
				foreach ( $parts as $part ) {
					$record[$part] = Site::object( $record[$part] ?? null );
					$record =& $record[$part];
				}
				$record = self::merge( $record, $group );
				unset( $record );
				$used[$id] = true;
			}
		}
		return self::merge( $resolved, $attrs );
	}

	public static function style( string $name, array $attrs, string $token, array &$rules, array &$queries ): bool {
		$font = match ( $name ) {
			'heading' => 'title.decoration.font.font',
			'button' => 'button.decoration.font.font',
			default => 'decoration.bodyFont.body.font',
		};
		$used = false;
		foreach ( self::DEVICES as $device => $query ) {
			$values = [];
			$fields = self::fields( $attrs, $font, $device );
			foreach ( self::FONT as $key => $property ) {
				$values[$property] = $fields[$key] ?? '';
			}
			foreach ( $name === 'button' ? [ 'module.decoration', 'button.decoration' ] : [ 'module.decoration' ] as $path ) {
				$spacing = self::fields( $attrs, "$path.spacing", $device );
				foreach ( [ 'padding', 'margin' ] as $kind ) {
					foreach ( [ 'top', 'right', 'bottom', 'left' ] as $side ) {
						if ( isset( $spacing[$kind][$side] ) ) {
							$values["$kind-$side"] = $spacing[$kind][$side];
						}
					}
				}
				$background = self::fields( $attrs, "$path.background", $device );
				$sizing = self::fields( $attrs, "$path.sizing", $device );
				$values['background-color'] = $background['color'] ?? $values['background-color'] ?? '';
				foreach ( [ 'width' => 'width', 'maxWidth' => 'max-width', 'minHeight' => 'min-height' ] as $key => $property ) {
					$values[$property] = $sizing[$key] ?? $values[$property] ?? '';
				}
			}
			foreach ( $values as $property => &$value ) {
				$value = CSS::value( $property, $value );
			}
			unset( $value );
			$values = array_filter( $values, static fn( $value ) => $value !== '' );
			if ( ! $values ) {
				continue;
			}
			$used = true;
			$selector = $name === 'button' ? ".$token, .$token > .wp-element-button" : ".$token";
			$rule = CSS::rules( $selector, $values );
			if ( $query !== '' ) {
				$queries[$query] = true;
				$rule = "@media $query { $rule }";
			}
			$rules[] = $rule;
		}
		return $used;
	}

	private static function fields( array $record, string $path, string $device ): array {
		return Site::object( JSON::get( $record, "$path.$device.value" ) );
	}
}
