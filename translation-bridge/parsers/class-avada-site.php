<?php
/**
 * Read native Avada Builder content, Library items, and layout assignments.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Parsers;

use DEVTB\TranslationBridge\Core\DEVTB_Site_Migration as Site;
use DEVTB\TranslationBridge\Utils\DEVTB_Portable_Markup as Markup;
use DEVTB\TranslationBridge\Utils\DEVTB_Site_Archive;
use DEVTB\TranslationBridge\Utils\DEVTB_WXR_Export;

final class DEVTB_Avada_Site {
	private const TAG = '/\[fusion_[\w-]+\b/i';
	private const LIBRARY_TYPES = [
		'fusion_template' => 'template', 'fusion_element' => 'element', 'fusion_tb_section' => 'section',
		'fusion_form' => 'form', 'fusion_off_canvas' => 'off-canvas', 'fusion_tb_page_card' => 'post-card',
	];
	private array $assignments = [];

	public function read( $content, string $filename ): ?array {
		if ( DEVTB_Site_Archive::matches( $content ) ) {
			$pages = DEVTB_Site_Archive::read( $content, 'Avada', function ( DEVTB_Site_Archive $archive ): array {
				$names = array_filter( $archive->names(), static fn( $name ) => ! str_starts_with( $name, '__MACOSX/' )
					&& preg_match( '/\.(?:xml|txt|html)$/iD', $name ) );
				sort( $names, SORT_STRING );
				$pages = [];
				foreach ( $names as $name ) {
					$raw = $archive->text( $name );
					if ( DEVTB_WXR_Export::matches( $raw ) ) {
						array_push( $pages, ...$this->wxr( $raw, $name ) );
					} elseif ( preg_match( self::TAG, $raw ) ) {
						$pages[] = $this->saved( $raw, $name );
					}
					$this->check_count( $pages );
				}
				return $pages;
			} );
			return $this->site( 'directory', $pages );
		}
		if ( ! is_string( $content ) ) {
			return null;
		}
		$content = Site::without_bom( $content );
		$wxr = DEVTB_WXR_Export::matches( $content );
		if ( ! $wxr && ! preg_match( '/\.(?:txt|html)$/iD', $filename ) ) {
			return null;
		}
		if ( strlen( $content ) > Site::MAX_INPUT ) {
			throw new \InvalidArgumentException( 'The Avada export exceeds 10 MB.' );
		}
		return $wxr ? $this->site( 'wordpress-wxr', $this->wxr( $content, $filename ?: 'avada-export.xml' ) )
			: $this->site( 'shortcodes', [ $this->saved( $content, $filename ) ] );
	}

	private function wxr( string $content, string $member ): array {
		$items = DEVTB_WXR_Export::items( $content, [
			'fusion_builder_content', '_fusion_builder_custom_css', '_wp_attachment_image_alt',
		], $base_url );
		$attachments = [];
		foreach ( $items as $item ) {
			if ( $item['type'] === 'attachment' && $item['id'] !== '' ) {
				$attachments[$item['id']] = [
					'url' => Markup::url( $item['attachment'] ), 'alt' => $item['meta']['_wp_attachment_image_alt'] ?? '',
				];
			}
		}
		$pages = [];
		foreach ( $items as $index => $item ) {
			$id = $item['id'] ?: (string) ( $index + 1 );
			if ( $item['type'] === 'fusion_tb_layout' ) {
				$data = Site::object( json_decode( $item['content'], true, 128 ) );
				$this->assignments[] = [ 'id' => $id, 'title' => $item['title'], 'source' => $member,
					'conditions' => Site::object( $data['conditions'] ?? null ), 'template_terms' => Site::object( $data['template_terms'] ?? null ) ];
				if ( count( $this->assignments ) > Site::MAX_DOCUMENTS ) {
					throw new \InvalidArgumentException( 'The Avada export contains more than 150 layout assignments.' );
				}
				continue;
			}
			if ( in_array( $item['type'], [ 'attachment', 'revision', 'nav_menu_item' ], true ) ) {
				continue;
			}
			$raw = preg_match( self::TAG, $item['content'] ) ? $item['content'] : ( $item['meta']['fusion_builder_content'] ?? '' );
			if ( ! preg_match( self::TAG, $raw ) ) {
				continue;
			}
			$title = $item['title'] ?: "Avada layout $id";
			$slug = Site::slug( $item['slug'] ?: $title ) ?: 'layout-' . Site::slug( $id );
			$kind = $this->kind( $item );
			$url = Markup::url( $item['url'] );
			$path = parse_url( $url, PHP_URL_PATH ) ?: '';
			$aliases = [];
			$placement = null;
			if ( $kind !== 'content' ) {
				$route = "/templates/$kind/$slug/";
				$placement = [ 'type' => $kind ];
			} else {
				$base = rtrim( parse_url( $base_url, PHP_URL_PATH ) ?: '', '/' );
				$route = $path;
				if ( $path === '' || preg_match( '/(?:^|&)(?:p|page_id)=/', parse_url( $url, PHP_URL_QUERY ) ?: '' ) ) {
					$route = "/$slug/";
				} elseif ( $base !== '' && parse_url( $url, PHP_URL_HOST ) === parse_url( $base_url, PHP_URL_HOST ) &&
					( rtrim( $path, '/' ) === $base || str_starts_with( $path, $base . '/' ) ) ) {
					$route = rtrim( $path, '/' ) === $base ? '/' : substr( $path, strlen( $base ) );
					$aliases[] = $path;
				}
			}
			$pages[] = $this->page( $raw, $member, $id, $title, $kind, $route, $attachments,
				[ 'aliases' => $aliases, 'source_url' => $url ], $placement, ! empty( $item['meta']['_fusion_builder_custom_css'] ) );
			$this->check_count( $pages );
		}
		return $pages;
	}

	private function kind( array $item ): string {
		$kind = self::LIBRARY_TYPES[$item['type']] ?? 'content';
		$section = $item['categories']['fusion_tb_category'][0] ?? '';
		if ( $kind === 'section' ) {
			return match ( $section ) {
				'header', 'footer' => $section,
				'page_title_bar' => 'page-title-bar',
				'content' => 'content-layout',
				default => $kind,
			};
		}
		return $kind;
	}

	private function saved( string $raw, string $member ): array {
		if ( ! preg_match( self::TAG, $raw ) ) {
			throw new \InvalidArgumentException( 'No Avada Builder shortcodes were found in the document.' );
		}
		$title = pathinfo( $member, PATHINFO_FILENAME );
		$path = preg_replace( '/\.[^.\/]+$/D', '', $member );
		$route = in_array( strtolower( $path ), [ 'index', 'home' ], true ) ? '/' : '/' . $path . '/';
		return $this->page( $raw, $member, $member, $title, 'content', $route, [], [], null, false );
	}

	private function page( string $raw, string $member, string $id, string $title, string $kind, string $route, array $attachments,
		array $metadata, ?array $placement, bool $css ): array {
		[ $components, $counts, $rebuild ] = ( new DEVTB_Avada_Layout( $attachments ) )->convert( $raw );
		if ( $placement ) {
			$metadata['placement'] = $placement;
			$rebuild[] = [ 'type' => 'layout-placement', 'reason' => 'Assign the Avada layout on the destination.' ];
		}
		if ( $css ) {
			$rebuild[] = [ 'type' => 'css', 'reason' => 'Review the exported Avada CSS on the destination.' ];
		}
		return Site::document( $id, $title, $kind, $member, $route, $metadata + [
			'components' => $components, 'source_counts' => $counts, 'rebuild' => $rebuild,
		] );
	}

	private function check_count( array $pages ): void {
		if ( count( $pages ) > Site::MAX_DOCUMENTS ) {
			throw new \InvalidArgumentException( 'The Avada export contains more than 150 documents.' );
		}
	}

	private function site( string $format, array $pages ): array {
		$routes = array_fill_keys( array_map( static fn( $page ) => rtrim( $page['route'], '/' ), $pages ), true );
		foreach ( $pages as &$page ) {
			$page['aliases'] = array_values( array_filter( $page['aliases'], static fn( $alias ) => ! isset( $routes[rtrim( $alias, '/' )] ) ) );
		}
		unset( $page );
		$issues = [ [ 'type' => 'theme-styles', 'reason' => 'Review Avada options, inline styles, and breakpoints.' ] ];
		if ( $this->assignments ) {
			$issues[] = [ 'type' => 'layout-placement', 'reason' => 'Recreate Avada layout conditions and section assignments.' ];
		}
		return [ 'source' => [ 'framework' => 'avada', 'format' => $format, 'version' => null ],
			'pages' => $pages, 'assets' => [], 'dependencies' => [], 'issues' => $issues,
		] + ( $this->assignments ? [ 'template_assignments' => $this->assignments ] : [] );
	}
}
