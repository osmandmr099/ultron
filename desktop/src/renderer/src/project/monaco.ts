import * as monaco from 'monaco-editor/editor/editor.api'
import 'monaco-editor/features/register.all'
import 'monaco-editor/languages/definitions/css/register'
import 'monaco-editor/languages/definitions/csharp/register'
import 'monaco-editor/languages/definitions/go/register'
import 'monaco-editor/languages/definitions/html/register'
import 'monaco-editor/languages/definitions/java/register'
import 'monaco-editor/languages/definitions/javascript/register'
import 'monaco-editor/languages/definitions/markdown/register'
import 'monaco-editor/languages/definitions/php/register'
import 'monaco-editor/languages/definitions/python/register'
import 'monaco-editor/languages/definitions/rust/register'
import 'monaco-editor/languages/definitions/sql/register'
import 'monaco-editor/languages/definitions/typescript/register'
import 'monaco-editor/languages/definitions/yaml/register'
import EditorWorker from 'monaco-editor/editor/editor.worker?worker'

self.MonacoEnvironment = { getWorker: () => new EditorWorker() }

const languages: Record<string, string> = {
  html: 'html', vue: 'html', css: 'css', js: 'javascript', mjs: 'javascript', jsx: 'javascript', json: 'javascript', ts: 'typescript', tsx: 'typescript',
  py: 'python', md: 'markdown', cs: 'csharp', go: 'go', java: 'java', php: 'php', rs: 'rust', sql: 'sql', yml: 'yaml', yaml: 'yaml'
}

export function languageOf(name: string): string {
  return languages[name.split('.').pop()?.toLowerCase() ?? ''] ?? 'plaintext'
}

export function applyTheme(theme: 'dark' | 'light'): void {
  const style = getComputedStyle(document.documentElement)
  const color = (name: string) => style.getPropertyValue(name).trim()
  const token = (name: string) => color(name).replace('#', '')
  monaco.editor.defineTheme('ultron', {
    base: theme === 'dark' ? 'vs-dark' : 'vs',
    inherit: true,
    rules: [
      { token: 'keyword', foreground: token('--syntax-key') },
      { token: 'tag', foreground: token('--syntax-name') },
      { token: 'attribute.name', foreground: token('--syntax-number') },
      { token: 'attribute.value', foreground: token('--syntax-text') },
      { token: 'string', foreground: token('--syntax-text') },
      { token: 'number', foreground: token('--syntax-number') },
      { token: 'comment', foreground: token('--soft') }
    ],
    colors: {
      'editor.background': color('--canvas'),
      'editor.foreground': color('--ink'),
      'editorLineNumber.foreground': color('--soft'),
      'editorLineNumber.activeForeground': color('--ink'),
      'editor.lineHighlightBorder': color('--line'),
      'editorWidget.background': color('--raised'),
      'editorWidget.border': color('--line')
    }
  })
  monaco.editor.setTheme('ultron')
}

export { monaco }
