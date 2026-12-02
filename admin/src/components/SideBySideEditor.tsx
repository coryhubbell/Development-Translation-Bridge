/**
 * Side-by-Side Editor Component
 * Main component for the visual interface
 */

import { useEffect } from 'react';
import { Allotment } from 'allotment';
import 'allotment/dist/style.css';
import MonacoEditor from './Monaco/MonacoEditor';
import PreviewPane from './Preview/PreviewPane';
import CorrectionPanel from './Corrections/CorrectionPanel';
import Toolbar from './Layout/Toolbar';
import FrameworkSelector from './Layout/FrameworkSelector';
import { useEditorStore } from '@/store/editorStore';
import type { Framework } from '@/types';

const siteFileTypes: Partial<Record<Framework, string[]>> = {
  elementor: ['.zip'],
  'elementor-4': ['.zip'],
  divi: ['.json'],
  'divi-5': ['.json'],
  bricks: ['.json', '.zip'],
  kadence: ['.html', '.txt', '.json', '.zip'],
  'beaver-builder': ['.xml', '.dat', '.json', '.zip'],
  avada: ['.xml', '.txt', '.html', '.zip'],
  thrive: ['.zip', '.xml', '.html', '.htm'],
};

function SideBySideEditor() {
  const { editor, isTranslating, siteExport, siteReport, setSiteExport } = useEditorStore();
  const exportExtensions = ['gutenberg', 'bootstrap'].includes(editor.targetFramework)
    ? (siteFileTypes[editor.sourceFramework] ?? [])
    : [];

  function downloadSiteReport() {
    if (!siteReport) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(siteReport, null, 2)], { type: 'application/json' }));
    const download = document.createElement('a');
    download.href = url;
    download.download = 'translation-bridge-site-report.json';
    download.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // Auto-translate on framework change or code change (debounced).
  // `translateCode` + the in-flight guard are read from the store at fire time
  // via getState() so the effect doesn't depend on (or re-fire from) them.
  useEffect(() => {
    if (!editor.sourceCode) {
      return;
    }
    const timer = setTimeout(() => {
      const state = useEditorStore.getState();
      if (!state.isTranslating) {
        void state.translateCode();
      }
    }, 1000); // 1 second debounce

    return () => clearTimeout(timer);
  }, [editor.sourceCode, editor.sourceFramework, editor.targetFramework]);

  return (
    <div className="h-screen flex flex-col bg-gray-50 dark:bg-gray-900">
      {/* Top Toolbar */}
      <div className="flex-shrink-0 border-b border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
        <Toolbar />
      </div>

      {/* Framework Selectors */}
      <div className="flex-shrink-0 px-6 py-4 bg-white dark:bg-gray-800 border-b border-gray-200 dark:border-gray-700">
        <div className="flex items-center gap-6">
          <FrameworkSelector
            label="Source Framework"
            value={editor.sourceFramework}
            onChange={(framework) =>
              useEditorStore.getState().setSourceFramework(framework)
            }
          />

          <div className="flex-shrink-0">
            <svg
              className="w-6 h-6 text-gray-400"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M13 7l5 5m0 0l-5 5m5-5H6"
              />
            </svg>
          </div>

          <FrameworkSelector
            label="Target Framework"
            value={editor.targetFramework}
            onChange={(framework) =>
              useEditorStore.getState().setTargetFramework(framework)
            }
          />

          {isTranslating && (
            <div className="flex items-center gap-2 text-sm text-primary-600 dark:text-primary-400">
              <div className="spinner" />
              <span>Translating...</span>
            </div>
          )}
        </div>
        {exportExtensions.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-3 text-sm text-gray-700 dark:text-gray-200">
            <label className="btn btn-secondary cursor-pointer">
              <span>Open site export</span>
              <input
                type="file"
                aria-label="Open site export"
                accept={exportExtensions.join(',')}
                className="sr-only"
                disabled={isTranslating}
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0];
                  if (file && exportExtensions.some((extension) => file.name.toLowerCase().endsWith(extension))) {
                    setSiteExport(file);
                  } else if (file) {
                    useEditorStore.getState().showNotification('error', 'Choose a supported site export: ' + exportExtensions.join(', '));
                  }
                  event.currentTarget.value = '';
                }}
              />
            </label>
            {siteExport && (
              <>
                <span>{siteExport.name}</span>
                <button type="button" className="underline" disabled={isTranslating} onClick={() => setSiteExport(null)}>
                  Clear export
                </button>
              </>
            )}
            {siteReport && (
              <button type="button" className="btn btn-secondary" onClick={downloadSiteReport}>
                Download site report ({siteReport.manifest.pages.length} documents)
              </button>
            )}
          </div>
        )}
      </div>

      {/* Main Content Area */}
      <div className="flex-1 overflow-hidden">
        <Allotment defaultSizes={[50, 50]}>
          {/* Left Pane - Source Code Editor */}
          <Allotment.Pane minSize={300}>
            <div className="h-full flex flex-col bg-white dark:bg-gray-800">
              <div className="px-6 py-3 border-b border-gray-200 dark:border-gray-700">
                <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-300">
                  Source Code ({editor.sourceFramework})
                </h2>
              </div>
              <div className="flex-1 overflow-hidden">
                <MonacoEditor
                  value={editor.sourceCode}
                  framework={editor.sourceFramework}
                  onChange={(value) =>
                    useEditorStore.getState().setSourceCode(value || '')
                  }
                  isReadOnly={Boolean(siteExport)}
                />
              </div>
            </div>
          </Allotment.Pane>

          {/* Right Pane - Translated Code / Preview */}
          <Allotment.Pane minSize={300}>
            <div className="h-full flex flex-col bg-white dark:bg-gray-800">
              <div className="px-6 py-3 border-b border-gray-200 dark:border-gray-700">
                <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-300">
                  Translated Code ({editor.targetFramework})
                </h2>
              </div>
              <div className="flex-1 overflow-hidden">
                <Allotment vertical defaultSizes={[70, 30]}>
                  {/* Translated Code Editor */}
                  <Allotment.Pane minSize={200}>
                    <MonacoEditor
                      value={editor.translatedCode}
                      framework={editor.targetFramework}
                      onChange={(value) =>
                        useEditorStore.getState().setTranslatedCode(value || '')
                      }
                      isReadOnly={false}
                    />
                  </Allotment.Pane>

                  {/* Live Preview */}
                  <Allotment.Pane minSize={100}>
                    <PreviewPane code={editor.translatedCode} />
                  </Allotment.Pane>
                </Allotment>
              </div>
            </div>
          </Allotment.Pane>
        </Allotment>
      </div>

      {/* Bottom Panel - Corrections */}
      <CorrectionPanel />
    </div>
  );
}

export default SideBySideEditor;
