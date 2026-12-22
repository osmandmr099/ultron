import { ChevronRight, File, FileCode, Image, X } from 'lucide-react'
import { useText, type Key } from '../i18n'
import type { Finding, FindingKind } from '../types'

const looks: Record<FindingKind, string> = { error: 'bg-danger', missing: 'bg-device', suggestion: 'bg-cloud' }
const kinds: FindingKind[] = ['error', 'missing', 'suggestion']

export function isImage(name: string): boolean {
  return /\.(svg|png|jpe?g|webp|gif|ico)$/i.test(name)
}

function Files({ files, current, changed, findings, onOpen }: Pick<Props, 'files' | 'current' | 'changed' | 'findings' | 'onOpen'>) {
  const rows: { path: string; label: string; depth: number; folder: boolean }[] = []
  const seen = new Set<string>()
  const sorted = [...files].sort((a, b) => Number(!a.includes('/')) - Number(!b.includes('/')) || a.localeCompare(b))
  for (const path of sorted) {
    const parts = path.split('/')
    parts.slice(0, -1).forEach((label, depth) => {
      const folder = parts.slice(0, depth + 1).join('/')
      if (!seen.has(folder)) rows.push({ path: folder, label, depth, folder: true })
      seen.add(folder)
    })
    rows.push({ path, label: parts[parts.length - 1], depth: parts.length - 1, folder: false })
  }
  return rows.map((row) => {
    const style = { paddingLeft: 10 + row.depth * 14 }
    if (row.folder) {
      return (
        <p key={row.path} style={style} className="flex h-7 items-center gap-1.5 text-[13px] text-soft">
          <ChevronRight size={13} className="rotate-90" />
          {row.label}
        </p>
      )
    }
    const own = findings.filter((item) => item.file === row.path)
    const Icon = isImage(row.path) ? Image : /\.(md|txt)$/.test(row.path) ? File : FileCode
    return (
      <button
        type="button"
        key={row.path}
        style={style}
        disabled={isImage(row.path)}
        className={`flex h-7 w-full items-center gap-2 rounded-md pr-2 text-left text-[13px] transition hover:bg-hover disabled:text-soft disabled:hover:bg-transparent ${current === row.path ? 'bg-hover' : ''}`}
        onClick={() => onOpen(row.path)}
      >
        <Icon size={14} className="shrink-0 text-soft" />
        <span className={`min-w-0 flex-1 truncate ${changed.includes(row.path) ? 'text-device' : ''}`}>{row.label}</span>
        {own.length > 0 && <span className="text-xs text-soft">{own.length}</span>}
      </button>
    )
  })
}

interface Props {
  files: string[]
  current: string | null
  changed: string[]
  findings: Finding[]
  busy: boolean
  onOpen: (file: string, line?: number) => void
  onDismiss: (id: number) => void
}

export function ProjectPanel(props: Props) {
  const t = useText()
  const { findings, busy, onOpen, onDismiss } = props
  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-line">
      <div className="max-h-[45%] shrink-0 overflow-y-auto p-2">
        <h2 className="px-2.5 pb-1 text-xs font-medium text-soft">{t('files')}</h2>
        <Files {...props} />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto border-t border-line p-2 pt-3">
        {findings.length === 0 && <p className="px-2.5 text-[13px] text-soft">{t('noFindings')}</p>}
        {kinds.map((kind) => {
          const items = findings.filter((item) => item.kind === kind)
          return items.length > 0 && (
            <section key={kind} className="mb-3">
              <h2 className="flex items-center gap-2 px-2.5 pb-1 text-xs font-medium text-soft">
                <i className={`size-2 rounded-full ${looks[kind]}`} />
                {t(`kind_${kind}` as Key)} ({items.length})
              </h2>
              {items.map((item) => (
                <div key={item.id} className="group flex items-start rounded-md hover:bg-hover">
                  <button type="button" title={item.detail} className="min-w-0 flex-1 px-2.5 py-1.5 text-left leading-snug" onClick={() => onOpen(item.file, item.line)}>
                    <span className="block text-[13px]">{item.title}</span>
                    <span className="text-xs text-soft">{item.file}:{item.line}</span>
                  </button>
                  <button
                    type="button"
                    title={t('dismiss')}
                    aria-label={`${t('dismiss')}: ${item.title}`}
                    disabled={busy}
                    className="m-1 grid size-6 shrink-0 place-items-center rounded text-soft opacity-0 group-hover:opacity-100 hover:text-ink focus-visible:opacity-100 disabled:hidden"
                    onClick={() => onDismiss(item.id)}
                  >
                    <X size={13} />
                  </button>
                </div>
              ))}
            </section>
          )
        })}
      </div>
    </aside>
  )
}
