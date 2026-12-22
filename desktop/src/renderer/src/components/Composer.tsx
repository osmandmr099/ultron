import { ArrowUp, AudioLines, BookOpen, Bug, CodeXml, Mic, Square } from 'lucide-react'
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { useText, type Key } from '../i18n'
import { useListener } from '../speech'
import type { CodeIntent, Message, Mode } from '../types'
import { IconButton } from './ui'
import { useVoiceChat } from './useVoiceChat'

const modes: { id: Mode; look: string }[] = [
  { id: 'auto', look: 'text-ink' },
  { id: 'local', look: 'text-device' },
  { id: 'cloud', look: 'text-cloud' }
]
const intents = [
  { id: 'debug', icon: Bug },
  { id: 'generate', icon: CodeXml },
  { id: 'explain', icon: BookOpen }
] as const

interface Props {
  busy: boolean
  onSend: (text: string, mode: Mode, intent: CodeIntent | null, handsFree?: boolean) => Promise<Message | null>
  onStop: () => void
}

export function Composer({ busy, onSend, onStop }: Props) {
  const t = useText()
  const [text, setText] = useState('')
  const [mode, setMode] = useState<Mode>('auto')
  const [intent, setIntent] = useState<CodeIntent | null>(null)
  const [problem, setProblem] = useState<Key | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const choice = useRef({ mode, intent })
  const listener = useListener()
  choice.current = { mode, intent }

  useEffect(() => {
    const element = input.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight, 220)}px`
  }, [text])

  function send() {
    const message = text.trim()
    if (!message || busy) return
    listener.cancel()
    void onSend(message, mode, intent)
    setText('')
  }

  function dictate() {
    setProblem(null)
    if (listener.state === 'listening') return listener.finish()
    const before = text ? `${text} ` : ''
    void listener.listen({
      silence: 2000,
      onLive: (heard) => setText(before + heard),
      onDone: (heard) => {
        setText(before + heard)
        input.current?.focus()
      },
      onProblem: setProblem
    })
  }

  const voice = useVoiceChat({
    listener,
    onHeard: setText,
    onProblem: setProblem,
    onAsk: (heard) => onSend(heard, choice.current.mode, choice.current.intent, true)
  })
  const { talking, speaking } = voice
  const listening = listener.state === 'listening'
  const hint = listening ? t('listening') : listener.state === 'transcribing' ? t('transcribing') : talking ? voice.hint : t('placeholder')

  return (
    <div>
      <div className="rounded-2xl border border-line bg-raised p-2.5 shadow-sm transition focus-within:border-soft">
        <textarea
          ref={input}
          autoFocus
          rows={1}
          maxLength={20000}
          value={text}
          readOnly={talking || listening}
          placeholder={hint}
          aria-label={t('placeholder')}
          className="block w-full resize-none bg-transparent px-2 pt-1.5 pb-3 placeholder:text-soft"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              send()
            }
          }}
        />
        <div className="flex flex-wrap items-center gap-1.5">
          <div role="group" aria-label={t('modeLabel')} className="mr-1.5 flex rounded-lg bg-canvas p-0.5">
            {modes.map(({ id, look }) => (
              <button
                type="button"
                key={id}
                aria-pressed={mode === id}
                className={`h-7 rounded-md px-2.5 text-[13px] transition ${mode === id ? `bg-hover font-medium ${look}` : 'text-soft hover:text-ink'}`}
                onClick={() => setMode(id)}
              >
                {t(id)}
              </button>
            ))}
          </div>
          {intents.map(({ id, icon: Icon }) => (
            <button
              type="button"
              key={id}
              aria-pressed={intent === id}
              className={`flex h-8 items-center gap-1.5 rounded-lg px-2 text-[13px] transition hover:bg-hover ${intent === id ? 'bg-hover font-medium text-ink' : 'text-soft'}`}
              onClick={() => setIntent(intent === id ? null : id)}
            >
              <Icon size={15} />
              {t(id)}
            </button>
          ))}
          <div className="ml-auto flex gap-1">
            {(!talking || speaking) && (
              <IconButton
                label={t(talking ? 'interrupt' : listening ? 'stopRecording' : 'record')}
                disabled={busy || listener.state === 'transcribing'}
                onClick={talking ? voice.interrupt : dictate}
                className={listening ? 'bg-hover text-device!' : ''}
              >
                {listening ? <Square size={13} fill="currentColor" /> : <Mic size={17} />}
              </IconButton>
            )}
            <button
              type="button"
              title={t(talking ? 'endVoice' : 'voiceChatHint')}
              aria-pressed={talking}
              disabled={!talking && (busy || listener.state !== 'off')}
              className={`flex h-8 items-center gap-2 rounded-lg px-2.5 text-[13px] font-medium transition disabled:opacity-40 ${talking ? 'bg-device text-canvas' : 'border border-line hover:bg-hover'}`}
              onClick={talking ? () => voice.end() : voice.start}
            >
              {talking ? (
                <span ref={listener.meter} className="wave" aria-hidden="true">
                  {[0.6, 1, 0.75].map((share) => <i key={share} style={{ '--share': share } as CSSProperties} />)}
                </span>
              ) : (
                <AudioLines size={16} />
              )}
              {t(talking ? 'endVoice' : 'voiceChat')}
            </button>
            <IconButton
              label={t(busy ? 'stop' : 'send')}
              disabled={!busy && (!text.trim() || talking)}
              onClick={busy ? onStop : send}
              className="bg-ink text-canvas! hover:bg-ink hover:opacity-85"
            >
              {busy ? <Square size={12} fill="currentColor" /> : <ArrowUp size={18} />}
            </IconButton>
          </div>
        </div>
      </div>
      {problem && <p role="alert" className="px-3 pt-2 text-sm text-danger">{t(problem)}</p>}
    </div>
  )
}
