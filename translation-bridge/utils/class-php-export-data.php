<?php
/**
 * Decode the data subset emitted by PHP-based builder exporters.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Utils;

final class DEVTB_PHP_Export_Data {
	private const MAX_BYTES = 10 * 1024 * 1024;
	private int $offset = 0;
	private int $remaining = 200000;

	private function __construct( private string $bytes ) {}

	public static function matches( string $value ): bool {
		return (bool) preg_match( '/^(?:[aOsbid]:|N;)/', ltrim( $value ) );
	}

	public static function read( string $value ): mixed {
		if ( strlen( $value ) > self::MAX_BYTES ) {
			throw new \InvalidArgumentException( 'The serialized builder data exceeds 10 MB.' );
		}
		$reader = new self( trim( $value ) );
		$data = $reader->value( 0 );
		if ( $reader->offset !== strlen( $reader->bytes ) ) {
			throw new \InvalidArgumentException( 'Unexpected data after a serialized builder export.' );
		}
		return $data;
	}

	private function take( int $length ): string {
		if ( $length < 0 || $length > strlen( $this->bytes ) - $this->offset ) {
			throw new \InvalidArgumentException( 'Invalid serialized builder data length.' );
		}
		$value = substr( $this->bytes, $this->offset, $length );
		$this->offset += $length;
		return $value;
	}

	private function expect( string $token ): void {
		if ( $this->take( strlen( $token ) ) !== $token ) {
			throw new \InvalidArgumentException( 'Invalid serialized builder data delimiter.' );
		}
	}

	private function scalar( string $delimiter ): string {
		$end = strpos( substr( $this->bytes, $this->offset, 64 ), $delimiter );
		if ( $end === false ) {
			throw new \InvalidArgumentException( 'Invalid serialized builder number.' );
		}
		$value = $this->take( $end );
		$this->expect( $delimiter );
		return $value;
	}

	private function integer( string $delimiter ): int {
		$number = $this->scalar( $delimiter );
		$value = filter_var( $number, FILTER_VALIDATE_INT );
		if ( $value === false ) {
			throw new \InvalidArgumentException( 'Invalid serialized builder integer.' );
		}
		return $value;
	}

	private function quoted(): string {
		$length = $this->integer( ':' );
		$this->expect( '"' );
		$text = $this->take( $length );
		$this->expect( '"' );
		if ( preg_match( '//u', $text ) !== 1 ) {
			throw new \InvalidArgumentException( 'Serialized builder text must be UTF-8.' );
		}
		return $text;
	}

	private function entries( int $depth ): array {
		$count = $this->integer( ':' );
		$this->expect( '{' );
		if ( $count < 0 || $count > intdiv( strlen( $this->bytes ) - $this->offset, 6 ) || $count > intdiv( $this->remaining, 2 ) ) {
			throw new \InvalidArgumentException( 'Invalid serialized builder entry count.' );
		}
		$values = [];
		for ( $index = 0; $index < $count; $index++ ) {
			if ( ! in_array( $this->bytes[$this->offset] ?? '', [ 's', 'i' ], true ) ) {
				throw new \InvalidArgumentException( 'Invalid serialized builder key.' );
			}
			$key = $this->value( $depth + 1 );
			if ( array_key_exists( $key, $values ) ) {
				throw new \InvalidArgumentException( 'Duplicate key in serialized builder data.' );
			}
			$values[$key] = $this->value( $depth + 1 );
		}
		$this->expect( '}' );
		return $values;
	}

	private function value( int $depth ): mixed {
		if ( $depth > 64 || --$this->remaining < 0 ) {
			throw new \InvalidArgumentException( 'Serialized builder data exceeds the supported tree size.' );
		}
		$type = $this->take( 1 );
		if ( $type === 'N' ) {
			$this->expect( ';' );
			return null;
		}
		$this->expect( ':' );
		switch ( $type ) {
			case 's':
				$text = $this->quoted();
				$this->expect( ';' );
				return $text;
			case 'i':
				return $this->integer( ';' );
			case 'b':
				$value = $this->scalar( ';' );
				if ( in_array( $value, [ '0', '1' ], true ) ) {
					return $value === '1';
				}
				break;
			case 'd':
				$value = $this->scalar( ';' );
				if ( is_numeric( $value ) && is_finite( (float) $value ) ) {
					return (float) $value;
				}
				break;
			case 'a':
				return $this->entries( $depth );
			case 'O':
				if ( $this->quoted() === 'stdClass' ) {
					$this->expect( ':' );
					return (object) $this->entries( $depth );
				}
				break;
		}
		throw new \InvalidArgumentException( 'Unsupported type in serialized builder data.' );
	}
}
