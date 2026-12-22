import { ArrowUp, Check, CircleAlert, FilePen, FilePlus, LoaderCircle, Mic, Minus, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Markdown } from '../components/Markdown'
import { IconButton } from '../components/ui'
import { useText, type Key } from '../i18n'
import { useListener } from '../speech'
import type { ProjectStep, Target } from '../types'

export type Block =
  | { kind: 'readings'; checking: boolean; items: { file: string; note?: string; count: number; done: boolean }[] }
  | { kind: 'plan'; again: boolean; steps: ProjectStep[] }

export interface Entry {
  id: number
  role: 'user' | 'agent'
  text: string
  model?: string
  blocks: Block[]
  error?: string
  stopped?: boolean
}

const commands: Key[] = ['askErrors', 'askMissing', 'askSuggestions']
const messages: Partial<Record<Key, string>> = {
  askErrors: 'Fix the errors you found',
  askMissing: 'Complete the missing parts and files',
  askSuggestions: 'Apply your suggestions'
}

function StepIcon({ step }: { step: ProjectStep }) {
  if (step.state === 'running') return <LoaderCircle size={14} className="shrink-0 animate-spin text-device" />
  if (step.state === 'done' || step.state === 'already') return <Check size={14} className="shrink-0 text-device" />
  if (step.state === 'failed') return <CircleAlert size={14} className="shrink-0 text-danger" />
  if (step.state === 'unchanged') return <Minus size={14} className="shrink-0 text-soft" />
  const Icon = step.action === 'create' ? FilePlus : FilePen
  return <Icon size={14} className="shrink-0 text-soft" />
}

function AgentEntry({ entry, live }: { entry: Entry; live: boolean }) {
  const t = useText()
  const quiet = entry.blocks.length === 0 && !entry.text && !entry.error
  return (
    <article className="space-y-3 text-sm">
      {(entry.model || entry.stopped) && <p className="text-xs text-soft">{[entry.model, entry.stopped && t('stopped')].filter(Boolean).join(', ')}</p>}
      {entry.blocks.map((block, index) => block.kind === 'readings' ? (
        <div key={index}>
          {block.checking && <p className="mb-2 font-medium">{t('checking')}</p>}
          <ol className="space-y-2">
            {block.items.map((item) => (
              <li key={item.file} className="flex gap-2">
                <span className="mt-1">
                  {item.done ? <Check size={14} className="text-device" /> : live ? <LoaderCircle size={14} className="animate-spin text-device" /> : <Minus size={14} className="text-soft" />}
                </span>
                <span className="min-w-0">
                  <span className="font-medium break-words">{item.file}</span>
                  <span className="text-soft"> {item.done ? `${item.count} ${t('found')}` : live ? t('reviewing') : ''}</span>
                  {item.note && <span className="selectable block text-[13px] text-soft">{item.note}</span>}
                </span>
              </li>
            ))}
          </ol>
        </div>
      ) : (
        <div key={index} className="rounded-xl border border-line bg-raised p-3">
          <p className="mb-2 font-medium">{t(block.again ? 'planAgain' : 'plan')}</p>
          <ol className="space-y-1.5">
            {block.steps.map((step) => (
              <li key={`${step.action}-${step.file}`} className="flex items-center gap-2 text-[13px]">
                <StepIcon step={step} />
                <span className="min-w-0 flex-1 truncate">{t(step.action === 'create' ? 'createFile' : 'editFile')} {step.file}</span>
                <span className="text-xs text-soft">{step.state === 'already' ? t('alreadyDone') : step.count || ''}</span>
              </li>
            ))}
          </ol>
        </div>
      ))}
      {entry.text && <Markdown text={entry.text} />}
      {live && quiet && <p className="pulse text-soft">{t('planning')}</p>}
      {entry.error && <p role="alert" className="selectable text-danger">{entry.error}</p>}
    </article>
  )
}

interface Props {
  entries: Entry[]
  busy: boolean
  target: Target
  onTarget: (target: Target) => void
  onSend: (text: string) => void
  onStop: () => void
}

export function ProjectChat({ entries, busy, target, onTarget, onSend, onStop }: Props) {
  const t = useText()
  const [text, setText] = useState('')
  const [problem, setProblem] = useState<Key | null>(null)
  const listener = useListener()
  const scroller = useRef<HTMLDivElement>(null)
  const listening = listener.state === 'listening'

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight })
  }, [entries])

  function send() {
    if (!text.trim() || busy) return
    listener.cancel()
    onSend(text.trim())
    setText('')
  }

  function dictate() {
    setProblem(null)
    if (listening) return listener.finish()
    void listener.listen({ silence: 1800, onLive: setText, onDone: setText, onProblem: setProblem })
  }

  return (
    <section aria-label={t('projectChat')} className="flex w-90 shrink-0 flex-col border-l border-line">
      <div ref={scroller} className="min-h-0 flex-1 space-y-6 overflow-y-auto p-4">
        {entries.map((entry, index) => entry.role === 'user' ? (
          <div key={entry.id} className="flex justify-end">
            <div className="selectable max-w-[88%] rounded-2xl rounded-br-md bg-hover px-3.5 py-2 text-sm break-words whitespace-pre-wrap">{entry.text}</div>
          </div>
        ) : (
          <AgentEntry key={entry.id} entry={entry} live={busy && index === entries.length - 1} />
        ))}
      </div>
      <div className="p-3 pt-0">
        <div className="mb-2 flex flex-wrap gap-1.5">
          {commands.map((key) => (
            <button
              type="button"
              key={key}
              disabled={busy}
              className="h-7 rounded-lg border border-line px-2.5 text-xs transition hover:bg-hover disabled:opacity-40"
              onClick={() => onSend(messages[key]!)}
            >
              {t(key)}
            </button>
          ))}
        </div>
        <div className="rounded-2xl border border-line bg-raised p-2 focus-within:border-soft">
          <textarea
            rows={2}
            maxLength={4000}
            value={text}
            readOnly={listener.state !== 'off'}
            placeholder={t(listening ? 'listening' : listener.state === 'transcribing' ? 'transcribing' : 'projectPlaceholder')}
            aria-label={t('projectPlaceholder')}
            className="block w-full resize-none bg-transparent px-1.5 pt-1 text-sm placeholder:text-soft"
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                send()
              }
            }}
          />
          <div className="flex items-center gap-1">
            <div role="group" aria-label={t('modeLabel')} className="mr-auto flex rounded-lg bg-canvas p-0.5">
              {(['local', 'cloud'] as const).map((id) => (
                <button
                  type="button"
                  key={id}
                  disabled={busy}
                  aria-pressed={target === id}
                  className={`h-6.5 rounded-md px-2 text-xs transition ${target === id ? `bg-hover font-medium ${id === 'local' ? 'text-device' : 'text-cloud'}` : 'text-soft hover:text-ink'}`}
                  onClick={() => onTarget(id)}
                >
                  {t(id)}
                </button>
              ))}
            </div>
            <IconButton label={t(listening ? 'stopRecording' : 'record')} disabled={busy || listener.state === 'transcribing'} onClick={dictate} className={listening ? 'bg-hover text-device!' : ''}>
              {listening ? <Square size={12} fill="currentColor" /> : <Mic size={16} />}
            </IconButton>
            <IconButton label={t(busy ? 'stop' : 'send')} disabled={!busy && !text.trim()} onClick={busy ? onStop : send} className="bg-ink text-canvas! hover:bg-ink hover:opacity-85">
              {busy ? <Square size={12} fill="currentColor" /> : <ArrowUp size={17} />}
            </IconButton>
          </div>
        </div>
        {problem && <p role="alert" className="px-1 pt-1.5 text-[13px] text-danger">{t(problem)}</p>}
        {target === 'cloud' && <p className="px-1 pt-1.5 text-xs text-soft">{t('cloudCodeHint')}</p>}
      </div>
    </section>
  )
}
