<?php
/**
 * Read WordPress export records without importing content or loading XML entities.
 *
 * @package DevelopmentTranslation_Bridge
 */

namespace DEVTB\TranslationBridge\Utils;

final class DEVTB_WXR_Export {
	public static function matches( string $content ): bool {
		return (bool) preg_match( '/^(?:\xEF\xBB\xBF)?(?:\s++|<!--.*?-->)*<(?:(?:\?xml|rss)\b|!DOCTYPE\b)/is', $content );
	}

	public static function items( string $xml, array $meta_keys, ?string &$base_url = null ): array {
		if ( ! class_exists( '\DOMDocument' ) ) {
			throw new \InvalidArgumentException( 'WordPress export conversion requires the PHP DOM extension.' );
		}
		if ( preg_match( '/<!\s*(?:DOCTYPE|ENTITY)\b/i', str_replace( "\0", '', $xml ) ) ) {
			throw new \InvalidArgumentException( 'WordPress exports must not include entity declarations.' );
		}
		$doc = new \DOMDocument();
		if ( ! $doc->loadXML( $xml, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING | LIBXML_COMPACT ) || $doc->doctype !== null ) {
			throw new \InvalidArgumentException( 'Expected a valid WordPress WXR export.' );
		}
		$xpath = new \DOMXPath( $doc );
		$version = $xpath->query( '/rss/channel/*[local-name()="wxr_version" and (starts-with(namespace-uri(),"http://wordpress.org/export/") or starts-with(namespace-uri(),"https://wordpress.org/export/"))]' )->item( 0 );
		if ( ! $version ) {
			throw new \InvalidArgumentException( 'Expected a WordPress WXR export.' );
		}
		$xpath->registerNamespace( 'wp', $version->namespaceURI );
		$xpath->registerNamespace( 'content', 'http://purl.org/rss/1.0/modules/content/' );
		$base_url = $xpath->evaluate( 'string(/rss/channel/wp:base_blog_url)' );
		$items = [];
		foreach ( $xpath->query( '/rss/channel/item' ) as $item ) {
			$meta = $categories = [];
			foreach ( $xpath->query( './wp:postmeta', $item ) as $entry ) {
				$key = $xpath->evaluate( 'string(wp:meta_key)', $entry );
				if ( in_array( $key, $meta_keys, true ) ) {
					$meta[$key] = $xpath->evaluate( 'string(wp:meta_value)', $entry );
				}
			}
			foreach ( $xpath->query( './category[@domain and @nicename]', $item ) as $category ) {
				$categories[$category->getAttribute( 'domain' )][] = $category->getAttribute( 'nicename' );
			}
			$items[] = [
				'id' => $xpath->evaluate( 'string(wp:post_id)', $item ),
				'type' => $xpath->evaluate( 'string(wp:post_type)', $item ),
				'title' => $xpath->evaluate( 'string(title)', $item ),
				'slug' => $xpath->evaluate( 'string(wp:post_name)', $item ),
				'url' => $xpath->evaluate( 'string(link)', $item ),
				'content' => $xpath->evaluate( 'string(content:encoded)', $item ),
				'attachment' => $xpath->evaluate( 'string(wp:attachment_url)', $item ),
				'meta' => $meta,
				'categories' => $categories,
			];
		}
		return $items;
	}
}
