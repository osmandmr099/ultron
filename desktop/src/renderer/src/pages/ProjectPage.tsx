import { FolderOpen, Save, SearchCode, Undo2, X } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Button, IconButton, Problem } from '../components/ui'
import { useText } from '../i18n'
import { ProjectChat, type Block, type Entry } from '../project/ProjectChat'
import { isImage, ProjectPanel } from '../project/ProjectPanel'
import type { Project, ProjectEvent, Target } from '../types'

const CodeView = lazy(() => import('../project/CodeView').then((module) => ({ default: module.CodeView })))

interface Tab {
  name: string
  text: string
  saved: string
  revision: number
  before: string | null
  comparing: boolean
}

interface Props {
  request: { path: string; turn: number } | null
  theme: 'dark' | 'light'
}

export function ProjectPage({ request, theme }: Props) {
  const t = useText()
  const [project, setProject] = useState<Project | null>(null)
  const [tabs, setTabs] = useState<Tab[]>([])
  const [current, setCurrent] = useState<string | null>(null)
  const [line, setLine] = useState<{ number: number; turn: number } | null>(null)
  const [entries, setEntries] = useState<Entry[]>([])
  const [busy, setBusy] = useState(false)
  const [target, setTarget] = useState<Target>('local')
  const [problem, setProblem] = useState('')
  const abort = useRef<AbortController | null>(null)
  const open = useRef<Tab[]>([])
  open.current = tabs
  const saveFirst = useRef('')
  saveFirst.current = t('saveFirst')

  const tab = tabs.find((item) => item.name === current) ?? null
  const unsaved = tabs.some((item) => item.text !== item.saved)
  const changed = tabs.filter((item) => item.before !== null).map((item) => item.name)

  const change = (name: string, values: Partial<Tab>) =>
    setTabs((before) => before.map((item) => item.name === name ? { ...item, ...values } : item))

  const show = useCallback(async (name: string, number?: number) => {
    setProblem('')
    try {
      const known = open.current.find((item) => item.name === name)
      if (!known || known.text === known.saved) {
        const { text } = await api.get<{ text: string }>(`/project/file?name=${encodeURIComponent(name)}`)
        setTabs((before) => {
          const tab = before.find((item) => item.name === name)
          if (!tab) return [...before, { name, text, saved: text, revision: 0, before: null, comparing: false }]
          if (tab.text !== tab.saved || tab.text === text) return before
          return before.map((item) => item.name === name ? { ...item, text, saved: text, revision: item.revision + 1 } : item)
        })
      }
      setCurrent(name)
      if (number) {
        change(name, { comparing: false })
        setLine({ number, turn: Date.now() })
      }
    } catch (error) {
      setProblem((error as Error).message)
    }
  }, [])

  const work = useCallback(async (message: string | null, where: Target) => {
    const controller = new AbortController()
    abort.current = controller
    let entry: Entry = { id: Date.now(), role: 'agent', text: '', blocks: [] }
    const question: Entry = { id: entry.id - 1, role: 'user', text: message ?? '', blocks: [] }
    setBusy(true)
    setProblem('')
    setEntries((before) => [...before, ...(message ? [question] : []), entry])
    const update = (values: Partial<Entry>) => {
      entry = { ...entry, ...values }
      setEntries((before) => [...before.slice(0, -1), entry])
    }
    const last = () => entry.blocks[entry.blocks.length - 1]
    const replaceLast = (block: Block) => update({ blocks: [...entry.blocks.slice(0, -1), block] })
    const reading = (values: { note?: string; done?: boolean; add?: number }) => {
      const block = last()
      if (block?.kind !== 'readings') return
      const { add = 0, ...rest } = values
      replaceLast({ ...block, items: block.items.map((item, index) => index === block.items.length - 1 ? { ...item, ...rest, count: item.count + add } : item) })
    }

    try {
      for await (const event of api.stream<ProjectEvent>('/project/work', { message, target: where }, controller.signal)) {
        if (event.type === 'model') update({ model: event.model })
        else if (event.type === 'reading') {
          const item = { file: event.file, count: 0, done: false }
          const block = last()
          if (block?.kind === 'readings') replaceLast({ ...block, items: [...block.items, item] })
          else update({ blocks: [...entry.blocks, { kind: 'readings', checking: entry.blocks.some((known) => known.kind === 'plan'), items: [item] }] })
          setProject((before) => before && { ...before, findings: before.findings.filter((item) => item.file !== event.file || item.kind === 'suggestion') })
          void show(event.file)
        } else if (event.type === 'finding') {
          reading({ add: 1 })
          setProject((before) => before && { ...before, findings: [...before.findings, event.finding] })
        } else if (event.type === 'note') reading({ note: event.note, done: true })
        else if (event.type === 'file_error') reading({ note: event.message, done: true })
        else if (event.type === 'plan') {
          const again = entry.blocks.some((known) => known.kind === 'plan')
          update({ blocks: [...entry.blocks, { kind: 'plan', again, steps: event.steps.map((step) => ({ ...step, state: 'waiting' })) }] })
        }
        else if (event.type === 'step') {
          const block = last()
          if (block?.kind === 'plan') replaceLast({ ...block, steps: block.steps.map((step, index) => index === event.index ? { ...step, state: event.state } : step) })
        } else if (event.type === 'change') {
          setTabs((before) => {
            const known = before.find((item) => item.name === event.file)
            const next: Tab = { name: event.file, text: event.after, saved: event.after, revision: (known?.revision ?? 0) + 1, before: known?.before ?? event.before, comparing: true }
            return known ? before.map((item) => item.name === event.file ? next : item) : [...before, next]
          })
          setCurrent(event.file)
        } else if (event.type === 'token') update({ text: entry.text + event.text })
        else if (event.type === 'error') update({ error: event.message })
        else if (event.type === 'done') setProject((before) => before && { ...before, files: event.files, findings: event.findings, can_undo: event.can_undo })
      }
    } catch (error) {
      if (controller.signal.aborted) {
        update({ stopped: true })
        for (let attempt = 0; attempt < 20; attempt++) {
          const state = await api.get<Project & { busy: boolean }>('/project').catch(() => null)
          if (state && !state.busy) {
            setProject(state)
            break
          }
          await new Promise((resolve) => setTimeout(resolve, 250))
        }
      } else update({ error: (error as Error).message })
    }
    setBusy(false)
  }, [show])

  const openFolder = useCallback(async (path: string) => {
    if (open.current.some((item) => item.text !== item.saved)) return setProblem(saveFirst.current)
    setProblem('')
    try {
      const opened = await api.post<Project>('/project', { path })
      setProject(opened)
      setTabs([])
      setCurrent(null)
      setEntries([])
      void work(null, 'local')
      setTarget('local')
    } catch (error) {
      setProblem((error as Error).message)
    }
  }, [work])

  useEffect(() => {
    if (request) void openFolder(request.path)
  }, [request, openFolder])

  async function chooseFolder() {
    const path = await window.ultron.chooseFolder()
    if (path) void openFolder(path)
  }

  async function save() {
    if (!tab || busy || tab.text === tab.saved) return
    try {
      const state = await api.put<Project>('/project/file', { name: tab.name, text: tab.text })
      change(tab.name, { saved: tab.text })
      setProject(state)
    } catch (error) {
      setProblem((error as Error).message)
    }
  }

  async function undo() {
    try {
      const result = await api.post<Project & { restored: string[]; kept: string[] }>('/project/undo')
      setProject(result)
      const kept: Tab[] = []
      for (const item of tabs) {
        if (!result.restored.includes(item.name)) kept.push(item)
        else if (result.files.includes(item.name)) {
          const { text } = await api.get<{ text: string }>(`/project/file?name=${encodeURIComponent(item.name)}`)
          kept.push({ name: item.name, text, saved: text, revision: item.revision + 1, before: null, comparing: false })
        }
      }
      setTabs(kept)
      if (!kept.some((item) => item.name === current)) setCurrent(kept[0]?.name ?? null)
      if (result.kept.length) setProblem(`${t('undoKept')} ${result.kept.join(', ')}`)
    } catch (error) {
      setProblem((error as Error).message)
    }
  }

  async function dismiss(id: number) {
    try {
      setProject(await api.remove<Project>(`/project/findings/${id}`))
    } catch (error) {
      setProblem((error as Error).message)
    }
  }

  function close(name: string) {
    const left = tabs.filter((item) => item.name !== name)
    setTabs(left)
    if (current === name) setCurrent(left[left.length - 1]?.name ?? null)
  }

  if (!project) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 px-8 text-center">
        <SearchCode size={40} strokeWidth={1.4} className="text-soft" />
        <h1 className="text-2xl font-semibold tracking-tight">{t('projectTitle')}</h1>
        <p className="max-w-md text-soft">{t('projectIntro')}</p>
        <Button primary onClick={chooseFolder}><FolderOpen size={16} />{t('openFolder')}</Button>
        {problem && <Problem>{problem}</Problem>}
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col border-t border-line">
      <div className="flex h-11 shrink-0 items-center gap-2 border-b border-line px-3">
        <p title={project.path} className="min-w-0 flex-1 truncate text-sm font-medium">{project.name}</p>
        {problem && <p role="alert" className="truncate text-[13px] text-danger">{problem}</p>}
        <Button className="h-8" disabled={busy || unsaved} onClick={() => work(null, target)}><SearchCode size={15} />{t('review')}</Button>
        <Button className="h-8" disabled={busy || unsaved || !project.can_undo} onClick={undo}><Undo2 size={15} />{t('undo')}</Button>
        <IconButton label={t('openFolder')} disabled={busy || unsaved} onClick={chooseFolder}><FolderOpen size={16} /></IconButton>
      </div>
      <div className="flex min-h-0 flex-1">
        <ProjectPanel files={project.files} current={current} changed={changed} findings={project.findings} busy={busy} onDismiss={dismiss} onOpen={(name, number) => !isImage(name) && void show(name, number)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex h-9 shrink-0 items-stretch border-b border-line bg-rail">
            <div role="tablist" className="flex min-w-0 flex-1 overflow-x-auto">
              {tabs.map((item) => (
                <div key={item.name} className={`flex shrink-0 items-center border-r border-line text-[13px] ${item.name === current ? 'bg-canvas' : 'text-soft hover:text-ink'}`}>
                  <button type="button" role="tab" aria-selected={item.name === current} title={item.name} className="h-full pr-1 pl-3" onClick={() => setCurrent(item.name)}>
                    {item.name.split('/').pop()}{item.text !== item.saved && ' •'}
                  </button>
                  <button type="button" aria-label={`${t('closeTab')} ${item.name}`} disabled={item.text !== item.saved} className="mr-1.5 grid size-5 place-items-center rounded text-soft hover:bg-hover disabled:opacity-30" onClick={() => close(item.name)}>
                    <X size={12} />
                  </button>
                </div>
              ))}
            </div>
            {tab?.before != null && (
              <button type="button" aria-pressed={tab.comparing} className={`shrink-0 px-3 text-[13px] ${tab.comparing ? 'text-device' : 'text-soft hover:text-ink'}`} onClick={() => change(tab.name, { comparing: !tab.comparing })}>
                {t('changes')}
              </button>
            )}
            {tab && tab.text !== tab.saved && <IconButton label={t('save')} disabled={busy} onClick={save}><Save size={15} /></IconButton>}
          </div>
          <div className="min-h-0 flex-1">
            {tab && (
              <Suspense fallback={null}>
                <CodeView
                  name={tab.name}
                  text={tab.text}
                  revision={tab.revision}
                  before={tab.comparing ? tab.before : null}
                  line={line}
                  findings={project.findings.filter((item) => item.file === tab.name)}
                  readOnly={busy}
                  theme={theme}
                  onChange={(text) => change(tab.name, { text })}
                  onSave={save}
                />
              </Suspense>
            )}
          </div>
        </div>
        <ProjectChat
          entries={entries}
          busy={busy}
          target={target}
          onTarget={setTarget}
          onSend={(text) => unsaved ? setProblem(t('saveFirst')) : void work(text, target)}
          onStop={() => abort.current?.abort()}
        />
      </div>
    </div>
  )
}
