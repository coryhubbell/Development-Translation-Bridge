<?php
/**
 * Native source regression coverage through the PHP translator.
 *
 * @package DevelopmentTranslation_Bridge
 */

use DEVTB\TranslationBridge\Core\DEVTB_Translator;
use DEVTB\TranslationBridge\Parsers\DEVTB_WPBakery_Parser;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;

class NativeSiteRuntimeTest extends TestCase {

	public static function targets(): array {
		return [
			'Gutenberg' => [ 'gutenberg' ],
			'Bootstrap' => [ 'bootstrap' ],
		];
	}

	private static function fixture( string $path ): string {
		return file_get_contents( DEVTB_ROOT . '/tests/fixtures/' . $path );
	}

	private function archive( array $members ): string {
		if ( ! class_exists( ZipArchive::class ) ) {
			$this->markTestSkipped( 'Site archive coverage requires PHP ZIP.' );
		}
		$path = tempnam( sys_get_temp_dir(), 'devtb-site-test-' );
		try {
			$archive = new ZipArchive();
			$this->assertTrue( $archive->open( $path, ZipArchive::OVERWRITE ) );
			foreach ( $members as $name => $bytes ) {
				$archive->addFromString( $name, $bytes );
			}
			$this->assertTrue( $archive->close() );
			return file_get_contents( $path );
		} finally {
			unlink( $path );
		}
	}

	#[DataProvider( 'targets' )]
	public function testBeaverDataAndThemerWxrKeepLayoutBoundariesAndPlacement( string $target ): void {
		$source = [
			'templates-header.dat' => self::fixture( 'beaver-builder/site/templates-header.dat' ),
			'site.xml' => self::fixture( 'beaver-builder/site/site.xml' ),
		];
		$translator = new DEVTB_Translator();
		$output = $translator->translate( $source['templates-header.dat'], 'beaver-builder', $target );
		$this->assertIsString( $output );
		$this->assertStringContainsString( 'Café — <a href="/kit/">Kit</a>', $output );
		$this->assertSame( 'beaver-template-data', $translator->get_stats()['site']['manifest']['source']['format'] );
		$this->assertSame( [ 'type' => 'header' ], $translator->get_stats()['site']['manifest']['pages'][0]['placement'] );

		$output = $translator->translate( $source['site.xml'], 'beaver-builder', $target );
		$this->assertIsString( $output );
		$this->assertStringContainsString( 'Site heading</h1>', $output );
		$this->assertStringContainsString( '&lt;script&gt;', $output );
		$this->assertStringNotContainsString( '<script>', $output );
		$site = $translator->get_stats()['site'];
		$part = $site['manifest']['pages'][0];
		$preflight = $site['preflight']['pages'][0];
		$this->assertSame( 'templates/part/shared.html', $part['output'] );
		$placement = [ 'type' => 'part', 'locations' => [ [ 'type' => 'post', 'id' => '7' ] ],
			'logic' => [ [ [ 'type' => 'user-role', 'value' => 'subscriber' ] ] ], 'hook' => 'fl_before_content', 'order' => '2' ];
		$this->assertEquals( $placement, $part['placement'] );
		$this->assertSame( $part['placement'], $preflight['placement'] );
		$this->assertSame( [ 'links' => 1 ], (array) $preflight['shortfalls'] );
		$this->assertContains( 'dynamic-fields', array_column( $preflight['rebuild'], 'type' ) );
		$this->assertContains( 'custom-html', array_column( $preflight['rebuild'], 'type' ) );
		$this->assertIsString( $translator->translate( $this->archive( $source ), 'beaver-builder', $target ) );
		$this->assertSame( [ 'templates/part/shared.html', 'templates/header/shared.html' ],
			array_column( $translator->get_stats()['site']['manifest']['pages'], 'output' ) );
	}

	public function testBeaverWxrResolvesPhotoFromAttachmentMetadata(): void {
		$record = [
			'photo' => (object) [ 'node' => 'photo', 'type' => 'module', 'settings' => (object) [ 'type' => 'photo', 'photo' => 81 ] ],
			'heading' => (object) [ 'node' => 'heading', 'type' => 'module', 'settings' => (object) [
				'type' => 'heading', 'heading' => '', 'connections' => (object) [ 'heading' => (object) [ 'object' => 'post', 'property' => 'title' ] ],
			] ],
		];
		$meta = serialize( $record );
		$xml = '<rss xmlns:wp="http://wordpress.org/export/1.2/"><channel><wp:wxr_version>1.2</wp:wxr_version>'
			. '<item><title>Photo</title><wp:post_id>42</wp:post_id><wp:post_type>page</wp:post_type>'
			. '<wp:postmeta><wp:meta_key>_fl_builder_data</wp:meta_key><wp:meta_value><![CDATA[' . $meta . ']]></wp:meta_value></wp:postmeta></item>'
			. '<item><wp:post_type>attachment</wp:post_type><wp:post_id>81</wp:post_id>'
			. '<wp:attachment_url>https://example.test/beaver.png</wp:attachment_url><wp:postmeta>'
			. '<wp:meta_key>_wp_attachment_image_alt</wp:meta_key><wp:meta_value>Proof photo</wp:meta_value></wp:postmeta></item></channel></rss>';
		$translator = new DEVTB_Translator();
		$output = $translator->translate( $xml, 'beaver-builder', 'gutenberg' );
		$this->assertIsString( $output );
		$this->assertStringContainsString( 'src="https://example.test/beaver.png" alt="Proof photo"', $output );
		$this->assertStringContainsString( 'data-devtb-dynamic="beaver-heading">Beaver heading needs destination setup.', $output );
		$this->assertSame( [ 'https://example.test/beaver.png' ], $translator->get_stats()['site']['preflight']['pages'][0]['remote_images'] );
	}

	public function testBeaverRejectsUnsupportedSerializedData(): void {
		$translator = new DEVTB_Translator();
		$parser = new \DEVTB\TranslationBridge\Parsers\DEVTB_Beaver_Builder_Parser();
		$invalid = 'O:5:"Other":0:{}';
		$this->assertFalse( $translator->translate( $invalid, 'beaver-builder', 'bootstrap', [ 'site_filename' => 'export.dat' ] ) );
		$this->assertFalse( $parser->is_valid_content( $invalid ) );
		$this->assertSame( [], $parser->parse( $invalid ) );
		$this->assertFalse( $translator->translate( 'a:0:{} extra', 'beaver-builder', 'gutenberg',
			[ 'site_filename' => 'export.dat' ] ) );
	}

	#[DataProvider( 'targets' )]
	public function testBricksTemplateAndGlobalArchiveKeepBoundariesAndDependencies( string $target ): void {
		$home = self::fixture( 'bricks/site/home.json' );
		$translator = new DEVTB_Translator();
		$this->assertIsString( $translator->translate( $home, 'bricks', $target ) );
		$this->assertSame( 'template-json', $translator->get_stats()['site']['manifest']['source']['format'] );
		$inner = $this->archive( [
			'manifest.json' => self::fixture( 'bricks/site/manifest.json' ),
			'structure/templates/home.json' => $home,
			'structure/templates/guide.json' => self::fixture( 'bricks/site/guide.json' ),
		] );
		$this->assertIsString( $translator->translate( $inner, 'bricks', $target ) );
		$this->assertContains( 'inferred_routes', array_column( $translator->get_stats()['site']['preflight']['issues'], 'type' ) );
		$outer = $this->archive( [ 'site.bricks.zip' => $inner, 'routes.csv' => "Template,Path\nHome,/\nGuide,/guide/\n" ] );
		$output = $translator->translate( 'data:application/zip;base64,' . base64_encode( $outer ), 'bricks', $target );
		$this->assertIsString( $output );
		$site = $translator->get_stats()['site'];
		$this->assertSame( 'global-zip', $site['manifest']['source']['format'] );
		$this->assertSame( '2.4.6', $site['manifest']['source']['version'] );
		$this->assertSame( [ 'index.html', 'guide.html' ], array_column( $site['manifest']['pages'], 'output' ) );
		$this->assertSame( [ 'missing' ], $site['preflight']['issues'][0]['missing'] );
		$this->assertSame( [], (array) $site['preflight']['pages'][0]['shortfalls'] );
		$href = $target === 'bootstrap' ? '#' . $site['manifest']['pages'][1]['anchor'] : '/guide/';
		$this->assertStringContainsString( 'href="' . $href . '"', $output );
		$this->assertStringContainsString( 'Your phone', $output );
		$this->assertStringContainsString( 'Send request', $output );
		$this->assertStringNotContainsString( '<form', $output );
	}

	#[DataProvider( 'targets' )]
	public function testKadenceBlocksPatternsAndArchiveKeepNestedButtons( string $target ): void {
		$native = self::fixture( 'kadence/native-3.9.2.html' );
		$pattern = wp_json_encode( [ '__file' => 'wp_block', 'title' => 'Field Guide', 'content' => $native ] );
		$translator = new DEVTB_Translator();
		$this->assertIsString( $translator->translate( $native, 'kadence', $target ) );
		$this->assertArrayNotHasKey( 'site', $translator->get_stats() );
		$output = $translator->translate( $native, 'kadence', $target, [ 'site_filename' => 'home.html' ] );
		$this->assertIsString( $output );
		$this->assertSame( 'block-html', $translator->get_stats()['site']['manifest']['source']['format'] );
		$this->assertStringContainsString( 'href="/field-guide/"', $output );
		$this->assertStringContainsString( 'href="/details/"', $output );
		$this->assertIsString( $translator->translate( $pattern, 'kadence', $target ) );
		$this->assertSame( 'pattern-json', $translator->get_stats()['site']['manifest']['source']['format'] );
		$archive = $this->archive( [ 'home.html' => $native, 'field-guide.json' => $pattern ] );
		$output = $translator->translate( $archive, 'kadence', $target );
		$this->assertIsString( $output );
		$site = $translator->get_stats()['site'];
		$this->assertSame( [ '/field-guide/', '/' ], array_column( $site['manifest']['pages'], 'route' ) );
		foreach ( $site['preflight']['pages'] as $page ) {
			$this->assertSame( 2, $page['source_counts']['links'] );
			$this->assertSame( [], (array) $page['shortfalls'] );
		}
		$this->assertSame( 2, substr_count( $output, 'See the details' ) );
		$this->assertSame( 2, substr_count( $output, 'Read the field guide' ) );
	}

	#[DataProvider( 'targets' )]
	public function testElementorWebsiteTemplateKeepsItsMixedPagesAndSharedDesign( string $target ): void {
		if ( ! class_exists( ZipArchive::class ) ) {
			$this->markTestSkipped( 'The Elementor ZIP route requires PHP ZIP.' );
		}
		$kit = self::fixture( 'elementor/mixed-elementor-4.4.2-kit.zip' );
		$translator = new DEVTB_Translator();
		$output = $translator->translate( 'data:application/zip;base64,' . base64_encode( $kit ), 'elementor', $target );
		$this->assertIsString( $output );
		foreach ( [ 'Legacy welcome', 'Atomic welcome', 'Legacy details', 'Atomic field guide', 'Elementor kit reference image',
			'devtb-el-class-e-gc-bridge-title', 'font-weight: 700', 'font-size: 36px', 'font-size: 24px' ] as $text ) {
			$this->assertStringContainsString( $text, $output );
		}
		$this->assertStringContainsString( 'id="details"', $output );
		$this->assertStringContainsString( $target === 'bootstrap' ? 'href="#details"' : '/field-guide/?from=kit#details', $output );
		$site = $translator->get_stats()['site'];
		$this->assertSame( [ 'framework' => 'elementor', 'format' => 'website-template', 'version' => '4.4.2' ], $site['manifest']['source'] );
		$this->assertSame( [ '/field-guide/', '/' ], array_column( $site['manifest']['pages'], 'route' ) );
		$this->assertSame( [ 'field-guide.html', 'index.html' ], array_column( $site['manifest']['pages'], 'output' ) );
		$this->assertSame( [ 'elementor-variables' => 2, 'elementor-classes' => 1, 'elementor-default-styles' => 1 ],
			array_column( $site['manifest']['dependencies'], 'count', 'type' ) );
		$this->assertNotEmpty( $site['preflight']['pages'][1]['remote_images'] );
		foreach ( $site['preflight']['pages'] as $page ) {
			$this->assertSame( [], (array) $page['shortfalls'] );
		}
		$this->assertNotFalse( $translator->translate( self::fixture( 'elementor/mixed-legacy-atomic.json' ), 'elementor', $target ) );
		$this->assertArrayNotHasKey( 'site', $translator->get_stats() );
	}

	#[DataProvider( 'targets' )]
	public function testDiviThemeBuilderSharesLayoutsDesignAndComponents( string $target ): void {
		$translator = new DEVTB_Translator();
		$output = $translator->translate( self::fixture( 'divi/site-theme-builder.json' ), 'divi-5', $target, [
			'divi_components' => self::fixture( 'divi/site-components.json' ),
		] );
		$this->assertIsString( $output );
		foreach ( [ 'Shared header', 'font-size: 32px', 'font-size: 20px', 'Shared component', 'Instance-only content',
			'Nested component', 'data-devtb-dynamic="post-content"' ] as $text ) {
			$this->assertStringContainsString( $text, $output );
		}
		$this->assertLessThan( strpos( $output, 'Instance-only content' ), strpos( $output, 'Shared component' ) );
		$this->assertLessThan( strpos( $output, 'Nested component' ), strpos( $output, 'Instance-only content' ) );
		$site = $translator->get_stats()['site'];
		$this->assertCount( $target === 'gutenberg' ? 5 : 3, $site['manifest']['pages'] );
		$this->assertSame( [ 'header' => '10', 'body' => '20' ], $site['manifest']['template_assignments'][1]['resolved_layouts'] );
		$this->assertSame( [ 'single-post' ], $site['manifest']['template_assignments'][1]['wordpress_templates'] );
		$this->assertArrayNotHasKey( 'header', $site['manifest']['template_assignments'][2]['resolved_layouts'] );
		$this->assertSame( [ 'Excluded' ], array_column( $site['preflight']['issues'], 'template' ) );
		$this->assertSame( [ '90' => 1, '91' => 1 ], (array) $site['manifest']['dependencies'][1]['components'] );
	}

	public function testElementorRejectsInvalidZipAndLocalizesBundledRaster(): void {
		if ( ! class_exists( ZipArchive::class ) ) {
			$this->markTestSkipped( 'The Elementor ZIP route requires PHP ZIP.' );
		}
		$translator = new DEVTB_Translator();
		$this->assertFalse( $translator->translate( 'data:application/zip;base64,broken', 'elementor', 'bootstrap' ) );
		$path = tempnam( sys_get_temp_dir(), 'devtb-test-' );
		try {
			file_put_contents( $path, self::fixture( 'elementor/mixed-elementor-4.4.2-kit.zip' ) );
			$archive = new ZipArchive();
			$this->assertTrue( $archive->open( $path ) );
			$png = self::fixture( 'elementor/mixed-kit-image.png' );
			$archive->addFromString( 'wp-content/uploads/2026/12/bridge-kit-image-2.png', $png );
			$archive->close();
			$output = $translator->translate( file_get_contents( $path ), 'elementor', 'gutenberg' );
			$this->assertIsString( $output );
			$this->assertStringContainsString( 'src="data:image/png;base64,' . base64_encode( $png ), $output );
			$this->assertStringContainsString( 'alt="Elementor kit reference image"', $output );
			$this->assertSame( hash( 'sha256', $png ), $translator->get_stats()['site']['manifest']['assets'][0]['sha256'] );
		} finally {
			unlink( $path );
		}
	}

	#[DataProvider( 'targets' )]
	public function testNativeOxygenRetainsSemanticContent( string $target ): void {
		$native = self::fixture( 'oxygen6/oxygen-6.2.3-page-meta.json' );
		$translator = new DEVTB_Translator();
		$output = $translator->translate( $native, 'oxygen-6', $target );
		$this->assertIsString( $output );

		foreach ( [
			'~<h1\b[^>]*>Oxygen migration — café guide</h1>~',
			'~<strong>formatted copy</strong>~',
			'~<a href="/guide/\?from=oxygen#details">Read the migration guide</a>~',
			'~<figure>\s*<img [^>]*alt="A migration proof image"[^>]*>\s*<figcaption>Native image reference</figcaption>~',
			'~<a href="/guide/">\s*<h2>Linked guide card</h2>\s*<p>Keep every nested child\.</p>\s*</a>~',
			'~<ul>\s*<li>.*First checklist item.*</li>\s*<li>.*Second checklist item.*</li>\s*</ul>~s',
		] as $pattern ) {
			$this->assertMatchesRegularExpression( $pattern, $output );
		}
		$this->assertSame( $output, $translator->translate( wp_json_encode( [ '_oxygen_data' => $native ] ), 'oxygen-6', $target ) );
		$this->assertSame( $output, $translator->translate( json_decode( $native, true )['tree_json_string'], 'oxygen-6', $target ) );
	}

	#[DataProvider( 'targets' )]
	public function testWpbakeryWxrPreservesPageBoundariesAndScopedStyles( string $target ): void {
		$wxr = self::fixture( 'wpbakery/responsive-wxr.xml' );
		$translator = new DEVTB_Translator();
		$output = $translator->translate( $wxr, 'wpbakery', $target );
		$this->assertIsString( $output );
		$this->assertMatchesRegularExpression( '~<h1\b[^>]*>Responsive WPBakery migration &amp; layout</h1>~', $output );
		$this->assertStringContainsString( 'Desktop and tablet message', $output );
		$this->assertStringContainsString( 'Details for site readers', $output );
		$this->assertStringContainsString( 'href="/details/"', $output );
		$this->assertStringContainsString( 'padding-top:48px!important', $output );
		$this->assertStringContainsString( 'padding-top:28px!important', $output );
		$this->assertStringContainsString( 'padding-top:14px!important', $output );
		$this->assertStringContainsString( 'display:none!important', $output );
		$this->assertStringNotContainsString( 'unrelated-theme-rule', $output );
		$this->assertStringContainsString( $target === 'gutenberg' ? 'style="flex-basis:50%"' : 'col-12 col-lg-6', $output );

		$site = $translator->get_stats()['site'];
		$pages = $site['manifest']['pages'];
		$this->assertSame( [ '30', '31' ], array_column( $pages, 'id' ) );
		$this->assertMatchesRegularExpression( '~<article\b[^>]*id="' . $pages[0]['anchor'] . '".*</article>.*<article\b[^>]*id="' . $pages[1]['anchor'] . '"~s', $output );
		$this->assertSame( [
			'only screen and (max-width: 1038px)', '(max-width: 692px)', '(max-width: 513px)',
		], $site['preflight']['pages'][0]['media_queries'] );
		$this->assertArrayHasKey( 'css', $site['preflight']['pages'][0]['rebuild'] );
		$this->assertSame( $output, $translator->translate( $wxr, 'wpbakery', $target ) );
		$this->assertSame( $site, $translator->get_stats()['site'] );
		$this->assertNotFalse( $translator->translate( self::fixture( 'wpbakery/simple-page.txt' ), 'wpbakery', $target ) );
		$this->assertArrayNotHasKey( 'site', $translator->get_stats() );
	}

	public function testWxrAttachmentsAndBuilderFallbacks(): void {
		$source = str_replace(
			'[vc_column_text]<p><a href="/details/">',
			'[vc_single_image image="40"][theme_feature title="Rebuild banner"]'
				. '[vc_column_text]<p style="text-align:left"><a href="/details/">',
			self::fixture( 'wpbakery/responsive-wxr.xml' )
		);
		$attachment = '<item><wp:post_type>attachment</wp:post_type><wp:post_id>40</wp:post_id>'
			. '<wp:attachment_url>https://example.test/media.png</wp:attachment_url><wp:postmeta>'
			. '<wp:meta_key>_wp_attachment_image_alt</wp:meta_key><wp:meta_value>Exported alt text</wp:meta_value>'
			. '</wp:postmeta></item>';
		$source = str_replace( '</channel>', $attachment . '</channel>', $source );
		$translator = new DEVTB_Translator();
		$output = $translator->translate( $source, 'wpbakery', 'gutenberg' );
		$this->assertIsString( $output );
		$this->assertStringContainsString( 'src="https://example.test/media.png"', $output );
		$this->assertStringContainsString( 'alt="Exported alt text"', $output );
		$this->assertStringContainsString( 'Rebuild banner (theme_feature)', $output );
		$this->assertMatchesRegularExpression( '~<!-- wp:html -->\s*<p style="text-align:left"><a href="/details/">~', $output );
		$this->assertArrayHasKey( 'theme_feature', $translator->get_stats()['site']['preflight']['pages'][0]['rebuild'] );
		$this->assertCount( 2, $translator->get_stats()['site']['manifest']['pages'] );
	}

	public function testInvalidNativeInputsFailBeforeConversion(): void {
		$translator = new DEVTB_Translator();
		$this->assertFalse( $translator->translate( '{"tree_json_string":"invalid"}', 'oxygen-6', 'gutenberg' ) );
		$wxr = self::fixture( 'wpbakery/responsive-wxr.xml' );
		$declared = str_replace( '<rss', '<!DOCTYPE rss><rss', $wxr );
		$rss = '<rss><channel><item>[vc_row]</item></channel></rss>';
		$parser = new DEVTB_WPBakery_Parser();
		$this->assertTrue( $parser->is_valid_content( $wxr ) );
		foreach ( [ $declared, $rss ] as $invalid ) {
			$this->assertFalse( $translator->translate( $invalid, 'wpbakery', 'bootstrap' ) );
			$this->assertFalse( $parser->is_valid_content( $invalid ) );
			$this->assertSame( [], $parser->parse( $invalid ) );
		}
	}
}
