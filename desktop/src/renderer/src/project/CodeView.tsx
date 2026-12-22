import { useEffect, useRef } from 'react'
import type { Finding } from '../types'
import { applyTheme, languageOf, monaco } from './monaco'

interface Props {
  name: string
  text: string
  revision: number
  before: string | null
  line: { number: number; turn: number } | null
  findings: Finding[]
  readOnly: boolean
  theme: 'dark' | 'light'
  onChange: (text: string) => void
  onSave: () => void
}

const options: monaco.editor.IEditorOptions = {
  fontFamily: "'JetBrains Mono Variable', Consolas, monospace",
  fontSize: 13,
  lineHeight: 21,
  minimap: { enabled: false },
  automaticLayout: true,
  scrollBeyondLastLine: false,
  padding: { top: 12, bottom: 12 }
}

const severity = {
  error: monaco.MarkerSeverity.Error,
  missing: monaco.MarkerSeverity.Warning,
  suggestion: monaco.MarkerSeverity.Info
}

export function CodeView({ name, text, revision, before, line, findings, readOnly, theme, onChange, onSave }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const editor = useRef<monaco.editor.IStandaloneCodeEditor | null>(null)
  const handlers = useRef({ onChange, onSave })
  const comparing = before !== null
  handlers.current = { onChange, onSave }

  useEffect(() => applyTheme(theme), [theme])

  useEffect(() => {
    const model = monaco.editor.createModel(text, languageOf(name))
    const original = comparing ? monaco.editor.createModel(before, languageOf(name)) : null
    let view: monaco.editor.IStandaloneCodeEditor | monaco.editor.IStandaloneDiffEditor
    if (original) {
      const diff = monaco.editor.createDiffEditor(box.current!, { ...options, renderSideBySide: false, readOnly: true, hideUnchangedRegions: { enabled: false } })
      diff.setModel({ original, modified: model })
      editor.current = diff.getModifiedEditor()
      view = diff
    } else {
      const plain = monaco.editor.create(box.current!, { ...options, model })
      plain.onDidChangeModelContent((event) => !event.isFlush && handlers.current.onChange(model.getValue()))
      plain.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => handlers.current.onSave())
      editor.current = plain
      view = plain
    }
    return () => {
      editor.current = null
      view.dispose()
      model.dispose()
      original?.dispose()
    }
  }, [name, revision, comparing, before])

  useEffect(() => {
    if (!comparing) editor.current?.updateOptions({ readOnly })
  }, [readOnly, name, revision, comparing])

  useEffect(() => {
    const model = editor.current?.getModel()
    if (!model) return
    monaco.editor.setModelMarkers(model, 'ultron', findings.map((item) => {
      const number = Math.min(item.line, model.getLineCount())
      return {
        severity: severity[item.kind], message: `${item.title}\n${item.detail}`, startLineNumber: number, endLineNumber: number,
        startColumn: model.getLineFirstNonWhitespaceColumn(number) || 1, endColumn: model.getLineMaxColumn(number)
      }
    }))
  }, [findings, name, revision, comparing])

  useEffect(() => {
    if (!line || !editor.current) return
    editor.current.revealLineInCenter(line.number)
    editor.current.setPosition({ lineNumber: line.number, column: 1 })
  }, [line, name, revision, comparing])

  return <div ref={box} className="selectable h-full" />
}
