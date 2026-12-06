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
	public function testAvadaWxrRoutesLibraryAndNestedContent( string $target ): void {
		$xml = <<<'XML'
<rss xmlns:wp="http://wordpress.org/export/1.2/" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><wp:wxr_version>1.2</wp:wxr_version><wp:base_blog_url>https://example.test/hosting</wp:base_blog_url>
<item><title>Home</title><link>https://example.test/hosting/</link><wp:post_id>10</wp:post_id><wp:post_type>page</wp:post_type>
<content:encoded><![CDATA[[fusion_builder_container][fusion_builder_row][fusion_builder_column type="1_2"]
[fusion_title size="2"]Welcome[/fusion_title][fusion_text]<p><a href="https://example.test/hosting/hosting/">Guide</a></p>[/fusion_text]
[fusion_builder_row_inner][fusion_builder_column_inner type="1_1"][fusion_imageframe image_id="42"][/fusion_imageframe][/fusion_builder_column_inner][/fusion_builder_row_inner]
[/fusion_builder_column][fusion_builder_column type="1_2"][fusion_accordion][fusion_toggle title="Details"]Read this[/fusion_toggle][/fusion_accordion][/fusion_builder_column]
[/fusion_builder_row][/fusion_builder_container]]]></content:encoded></item>
<item><title>Hosting</title><link>https://example.test/hosting/hosting/</link><wp:post_id>11</wp:post_id><wp:post_type>page</wp:post_type>
<content:encoded><![CDATA[[fusion_title]Hosting guide[/fusion_title][fusion_code]W2NvbnRhY3QtZm9ybS03XQ==[/fusion_code]]]></content:encoded></item>
<item><title>Navigation</title><wp:post_id>21</wp:post_id><wp:post_type>fusion_tb_section</wp:post_type>
<category domain="fusion_tb_category" nicename="header">Header</category>
<content:encoded><![CDATA[[fusion_text]Library header[/fusion_text]]]></content:encoded></item>
<item><title>Default Layout</title><wp:post_id>22</wp:post_id><wp:post_type>fusion_tb_layout</wp:post_type>
<content:encoded><![CDATA[{"conditions":["all"],"template_terms":{"header":21}}]]></content:encoded></item>
<item><wp:post_type>attachment</wp:post_type><wp:post_id>42</wp:post_id>
<wp:attachment_url>https://example.test/avada.png</wp:attachment_url><wp:postmeta>
<wp:meta_key>_wp_attachment_image_alt</wp:meta_key><wp:meta_value>Library image</wp:meta_value></wp:postmeta></item>
</channel></rss>
XML;
		$translator = new DEVTB_Translator();
		$output = $translator->translate( $xml, 'avada', $target );
		$this->assertIsString( $output );
		$this->assertStringContainsString( 'src="https://example.test/avada.png" alt="Library image"', $output );
		$this->assertStringContainsString( '<summary>Details</summary>', $output );
		$this->assertStringNotContainsString( '[contact-form-7]', $output );
		$site = $translator->get_stats()['site'];
		$this->assertSame( [ '/', '/hosting/', '/templates/header/navigation/' ], array_column( $site['manifest']['pages'], 'route' ) );
		$this->assertSame( [ 'type' => 'header' ], $site['preflight']['pages'][2]['placement'] );
		$this->assertSame( [ 'header' => 21 ], $site['manifest']['template_assignments'][0]['template_terms'] );
		$this->assertContains( 'contact-form-7', array_column( $site['preflight']['pages'][1]['rebuild'], 'type' ) );
		foreach ( $site['preflight']['pages'] as $page ) {
			$this->assertSame( [], (array) $page['shortfalls'] );
		}
		if ( $target === 'bootstrap' ) {
			$this->assertStringContainsString( 'href="#' . $site['manifest']['pages'][1]['anchor'] . '"', $output );
			$this->assertStringContainsString( 'col-12 col-lg-6', $output );
		}
	}

	#[DataProvider( 'targets' )]
	public function testThrivePackagePreservesMediaSectionsAndLightbox( string $target ): void {
		$id = 'c4ca4238a0b923820dcc509a6f75849b';
		$png = base64_decode( 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z1z8AAAAASUVORK5CYII=' );
		$config = [
			'post_title' => 'Migration kit', 'tve_version' => '3.9.3', 'tve_landing_page' => 'test-kit',
			'tve_custom_css' => 'p { color: red; }', 'image_map' => [ $id => 'photo' ],
			'sections' => [ 'header' => [ 'meta_input' => [ 'tve_updated_post' => '<p>Header café</p>' ] ] ],
			'lightbox' => [ '101' => [ 'post_title' => 'Welcome dialog' ] ],
		];
		$html = '<div class="tcb-flex-row"><div class="tcb-flex-col" style="--tcb-col-width: 50%">'
			. '<h1 id="welcome">Start here</h1><img src="{{img=' . $id . '}}" alt="Embedded photo"></div>'
			. '<div class="tcb-flex-col"><p><a href="#welcome">Jump</a></p>'
			. '<form><label>Name</label><input placeholder="Your name"></form>'
			. '<p data-tcb-events="placeholder">[tcb_example] Plain text</p></div></div>';
		$zip = $this->archive( [
			'kit/lp.json' => json_encode( $config ), 'kit/lp.html' => $html, 'kit/images/' . $id . '.img_file' => $png,
			'kit/lightboxes/101.html' => '<h2>Lightbox</h2>',
		] );
		$translator = new DEVTB_Translator();
		$output = $translator->translate( $zip, 'thrive', $target, [ 'site_filename' => 'landing.zip' ] );
		$this->assertIsString( $output, json_encode( $translator->get_errors() ) );
		$this->assertStringContainsString( 'src="data:image/png;base64,', $output );
		$this->assertStringContainsString( 'Header café', $output );
		$this->assertStringContainsString( 'Your name', $output );
		$this->assertStringNotContainsString( '<form', $output );
		$this->assertStringNotContainsString( '[tcb_example]', $output );
		$site = $translator->get_stats()['site'];
		$this->assertSame( '3.9.3', $site['manifest']['source']['version'] );
		$this->assertSame( [ 'landing-page', 'lightbox' ], array_column( $site['manifest']['pages'], 'kind' ) );
		$this->assertSame( hash( 'sha256', $png ), $site['manifest']['assets'][0]['sha256'] );
		$this->assertSame( [], (array) $site['preflight']['pages'][0]['shortfalls'] );
		$this->assertContains( 'lead-form', array_column( $site['preflight']['pages'][0]['rebuild'], 'type' ) );
		$this->assertContains( 'element-event', array_column( $site['preflight']['pages'][0]['rebuild'], 'type' ) );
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
	public function testBricksResolvesEmbeddedAndArchiveComponentTrees( string $target ): void {
		$json = self::fixture( 'bricks/site/components-template.json' );
		$template = json_decode( $json, true, 128, JSON_THROW_ON_ERROR );
		$definitions = $template['components'];
		$refs = array_map( static fn( $definition ) => [ 'id' => $definition['id'] ], $definitions );
		$template_path = 'structure/templates/notice.json';
		$component_path = 'structure/components/notices.json';
		$manifest = [
			'schema' => 'bricks/unified-global-transfer', 'version' => 1, 'site' => [ 'bricksVersion' => '2.4.6' ],
			'types' => [ 'templates' => [ 'items' => [ [ 'path' => $template_path, 'requires' => [ 'components' => $refs ] ] ] ] ],
		];
		$embedded_zip = $this->archive( [ 'manifest.json' => wp_json_encode( $manifest ), $template_path => $json ] );
		unset( $template['components'] );
		$manifest['types']['components'] = [ 'items' => array_map( static fn( $ref ) => $ref + [ 'path' => $component_path ], $refs ) ];
		$library_zip = $this->archive( [
			'manifest.json' => wp_json_encode( $manifest ),
			$template_path => wp_json_encode( $template ),
			$component_path => wp_json_encode( [ 'components' => $definitions ] ),
		] );
		foreach ( [ 'json' => $json, 'embedded' => $embedded_zip, 'library' => $library_zip ] as $mode => $source ) {
			$translator = new DEVTB_Translator();
			$output = $translator->translate( $source, 'bricks', $target );
			$this->assertIsString( $output );
			$this->assertSame( 2, substr_count( $output, 'Shared notice heading' ) );
			$this->assertSame( 2, substr_count( $output, 'Nested badge heading' ) );
			$this->assertStringNotContainsString( 'Detached definition heading', $output );
			$this->assertStringNotContainsString( 'Instance title', $output );
			$preflight = $translator->get_stats()['site']['preflight'];
			$page = $preflight['pages'][0];
			$this->assertSame( 4, $page['source_counts']['headings'] );
			$this->assertSame( 4, $page['generated_counts']['headings'] );
			$this->assertSame( [ 'second' ], array_column( $page['rebuild'], 'element' ) );
			$this->assertSame( [ 'bricks-component-overrides' ], array_column( $page['rebuild'], 'type' ) );
			$this->assertSame( [], array_column( $preflight['issues'], 'missing' ) );
			if ( $mode === 'json' ) {
				$this->assertSame( [ 'global_variables' => 1, 'components' => 2 ], array_column( $preflight['dependencies'], 'count', 'type' ) );
			}
		}
	}

	public function testBricksReportsMissingAndCyclicComponentsAndLegacyVariableData(): void {
		$source = json_decode( self::fixture( 'bricks/site/components-template.json' ), true, 128, JSON_THROW_ON_ERROR );
		$source['global_variables'] = $source['globalVariables'];
		unset( $source['globalVariables'] );
		$source['content'][1]['cid'] = 'unavailable';
		$source['components'][1]['elements'][0]['cid'] = 'notice';
		$translator = new DEVTB_Translator();
		$this->assertIsString( $translator->translate( wp_json_encode( $source ), 'bricks', 'bootstrap' ) );
		$preflight = $translator->get_stats()['site']['preflight'];
		$this->assertSame( 1, array_column( $preflight['dependencies'], 'count', 'type' )['global_variables'] );
		$findings = array_column( $preflight['pages'][0]['rebuild'], 'reason', 'element' );
		$this->assertStringContainsString( 'cyclic', $findings['first--badge-instance'] );
		$this->assertStringContainsString( 'Supply', $findings['second'] );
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
		$this->assertStringContainsString( 'devtb-kadence-heading-desktop-left', $output );
		$this->assertStringContainsString( '@media (max-width: 1024px)', $output );
		$this->assertStringContainsString( '.devtb-kadence-heading-tablet-center', $output );
		$this->assertStringContainsString( 'background-color:#3633e1;color:#ffffff', $output );
		$this->assertStringContainsString( '<p>Core paragraph beside Kadence blocks</p>', $output );
		foreach ( $site['preflight']['pages'] as $page ) {
			$this->assertSame( [ '(max-width: 1024px)' ], $page['media_queries'] );
		}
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
	public function testElementorPlainPermalinksUseDistinctRoutes( string $target ): void {
		$origin = 'https://legacy.example';
		$manifest = [
			'elementor_version' => '4.3.1',
			'site' => $origin,
			'content' => [
				'page' => [
					3 => [ 'title' => 'Home', 'url' => $origin . '/' ],
					5 => [ 'title' => 'Field Guide', 'url' => $origin . '/?page_id=5' ],
					7 => [ 'title' => 'Field Guide', 'url' => $origin . '/?page_id=7' ],
				],
				'post' => [ 11 => [ 'title' => 'Dispatch', 'url' => $origin . '/?p=11' ] ],
			],
		];
		$members = [ 'manifest.json' => json_encode( $manifest, JSON_THROW_ON_ERROR ) ];
		$first = $origin . '/?page_id=5';
		foreach ( [
			'page/3' => '<a href="' . $first . '&amp;from=home#details">First</a> <a href="/?page_id=7">Second</a> <a href="/?p=11">Dispatch</a> <a href="/?page_id=999">Missing</a>',
			'page/5' => '<span id="details">First guide</span>',
			'page/7' => 'Another guide',
			'post/11' => 'Dispatch notes',
		] as $member => $content ) {
			$members[ "content/$member.json" ] = json_encode( [
				'content' => [ [ 'id' => 'editor', 'elType' => 'widget', 'widgetType' => 'text-editor',
					'settings' => [ 'editor' => "<p>$content</p>" ], 'elements' => [] ] ],
			], JSON_THROW_ON_ERROR );
		}

		$translator = new DEVTB_Translator();
		$output = $translator->translate( $this->archive( $members ), 'elementor', $target );
		$this->assertIsString( $output );
		$site = $translator->get_stats()['site'];
		$this->assertSame( [ '/', '/field-guide-5/', '/field-guide-7/', '/dispatch-11/' ],
			array_column( $site['manifest']['pages'], 'route' ) );
		$this->assertSame( [ '/?page_id=999' ], $site['preflight']['pages'][0]['unresolved_links'] );
		if ( $target === 'bootstrap' ) {
			$this->assertStringContainsString( 'href="#details" data-devtb-source-url="' . $first . '&amp;from=home#details"', $output );
			$this->assertStringContainsString( 'href="#' . $site['manifest']['pages'][2]['anchor'] . '"', $output );
			$this->assertStringContainsString( 'href="#' . $site['manifest']['pages'][3]['anchor'] . '"', $output );
		}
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

	#[DataProvider( 'targets' )]
	public function testDiviThemeBuilderExpandsNativeCompanionAndEmbeddedComponents( string $target ): void {
		$theme = self::fixture( 'divi/site-native-theme-builder.json' );
		$companion = self::fixture( 'divi/site-native-components.json' );
		$embedded = json_decode( $theme, true, 512, JSON_THROW_ON_ERROR );
		$embedded['layouts']['403871']['components'] = json_decode( $companion, true, 512, JSON_THROW_ON_ERROR )['components'];
		foreach ( [
			[ $theme, [ 'divi_components' => $companion ] ],
			[ json_encode( $embedded, JSON_THROW_ON_ERROR ), [] ],
		] as [ $input, $options ] ) {
			$translator = new DEVTB_Translator();
			$output = $translator->translate( $input, 'divi-5', $target, $options );
			$this->assertIsString( $output );
			$this->assertStringContainsString( 'Synthetic shared title', $output );
			$this->assertStringNotContainsString( 'Synthetic instance override', $output );
			$site = $translator->get_stats()['site'];
			$manifest = $site['manifest'];
			$this->assertSame( '5.19.0', $manifest['source']['version'] );
			$this->assertSame( [ 'body' => '403871' ], $manifest['template_assignments'][0]['resolved_layouts'] );
			$this->assertSame( [ '403872' => 1 ], (array) $manifest['dependencies'][0]['components'] );
			$pages = array_column( $site['preflight']['pages'], null, 'id' );
			$findings = $pages['template-1']['rebuild'];
			$this->assertSame( [ 'divi-component-overrides' ], array_column( $findings, 'type' ) );
			$this->assertSame( [ '403872' ], array_column( $findings, 'id' ) );
		}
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
