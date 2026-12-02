<?php
/**
 * Read bounded site archives without extracting entries to disk.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Utils;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;

final class DEVTB_Site_Archive {
	private const MAX_EXPANDED = 32 * 1024 * 1024;
	private const MAX_ENTRIES = 2048;
	private const MAX_JSON = 4 * 1024 * 1024;
	private array $members = [];

	private function __construct( private \ZipArchive $zip, private string $source ) {
		if ( $zip->numFiles > self::MAX_ENTRIES ) {
			throw new \InvalidArgumentException( "The $source ZIP has too many entries." );
		}
		$total = 0;
		$seen = [];
		for ( $index = 0; $index < $zip->numFiles; $index++ ) {
			$record = $zip->statIndex( $index );
			$name = $record['name'] ?? '';
			$relative = rtrim( $name, '/' );
			$flags = $os = 0;
			$zip->getExternalAttributesIndex( $index, $os, $flags );
			if ( $relative === '' || preg_match( '~[\\\\:\\x00-\\x1f]|(?:^|/)(?:\\.{1,2})(?:/|$)~', $relative )
				|| str_starts_with( $relative, '/' ) || str_contains( $relative, '//' ) || ( ( $flags >> 16 ) & 0170000 ) === 0120000
				|| isset( $seen[$relative] ) || ! empty( $record['encryption_method'] ) ) {
				throw new \InvalidArgumentException( "The $source ZIP contains an unsupported entry." );
			}
			$seen[$relative] = true;
			$total += (int) ( $record['size'] ?? 0 );
			if ( $total > self::MAX_EXPANDED ) {
				throw new \InvalidArgumentException( "The $source ZIP expands beyond 32 MB." );
			}
			if ( ! str_ends_with( $name, '/' ) ) {
				$this->members[$name] = $index;
			}
		}
	}

	public static function matches( $content ): bool {
		return is_string( $content ) && ( str_starts_with( $content, Site::ZIP_PREFIX ) || str_starts_with( $content, "PK\x03\x04" ) );
	}

	public static function read( string $content, string $source, callable $parse ): array {
		if ( ! class_exists( '\ZipArchive' ) ) {
			throw new \InvalidArgumentException( "$source ZIP conversion requires the PHP ZIP extension." );
		}
		if ( str_starts_with( $content, Site::ZIP_PREFIX ) ) {
			$encoded = substr( $content, strlen( Site::ZIP_PREFIX ) );
			if ( strlen( $encoded ) > (int) ceil( Site::MAX_INPUT / 3 ) * 4 ) {
				throw new \InvalidArgumentException( "The $source ZIP exceeds 10 MB." );
			}
			$content = base64_decode( $encoded, true );
		}
		if ( ! is_string( $content ) || ! str_starts_with( $content, "PK\x03\x04" ) || strlen( $content ) > Site::MAX_INPUT ) {
			throw new \InvalidArgumentException( "Expected a $source ZIP of up to 10 MB." );
		}
		$path = tempnam( sys_get_temp_dir(), 'devtb-site-' );
		if ( $path === false ) {
			throw new \RuntimeException( "Could not stage the $source archive." );
		}
		$zip = new \ZipArchive();
		try {
			if ( file_put_contents( $path, $content ) !== strlen( $content ) || $zip->open( $path, \ZipArchive::RDONLY | \ZipArchive::CHECKCONS ) !== true ) {
				throw new \InvalidArgumentException( "The $source export is not a valid ZIP." );
			}
			try {
				return $parse( new self( $zip, $source ) );
			} finally {
				$zip->close();
			}
		} finally {
			unlink( $path );
		}
	}

	public function names(): array {
		return array_keys( $this->members );
	}

	public function has( string $name ): bool {
		return isset( $this->members[$name] );
	}

	public function bytes( string $name, int $limit = self::MAX_JSON ): ?string {
		$index = $this->members[$name] ?? null;
		if ( $index === null ) {
			return null;
		}
		$bytes = $this->zip->getFromIndex( $index, $limit + 1 );
		return is_string( $bytes ) && strlen( $bytes ) <= $limit ? $bytes : null;
	}

	public function text( string $name ): string {
		$raw = $this->bytes( $name );
		if ( $raw === null ) {
			throw new \InvalidArgumentException( "A {$this->source} ZIP member is missing, unreadable, or exceeds 4 MB." );
		}
		return Site::without_bom( $raw );
	}

	public function json( string $name ): array {
		if ( ! $this->has( $name ) ) {
			return [];
		}
		$data = json_decode( $this->text( $name ), true, 128, JSON_THROW_ON_ERROR );
		if ( ! is_array( $data ) ) {
			throw new \InvalidArgumentException( "A {$this->source} ZIP member does not contain JSON records." );
		}
		return $data;
	}
}
