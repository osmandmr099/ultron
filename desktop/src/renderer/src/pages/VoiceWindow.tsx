import { AudioLines, ExternalLink, Mic, X } from 'lucide-react'
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { api } from '../api'
import { Logo } from '../components/Logo'
import { Markdown } from '../components/Markdown'
import { ActionCard, TaskList } from '../components/MessageView'
import { Button, IconButton } from '../components/ui'
import { useVoiceChat } from '../components/useVoiceChat'
import { useText, type Key } from '../i18n'
import { useListener } from '../speech'
import type { Action, Message } from '../types'

const YES = /^(yes|yeah|yep|sure|ok|okay|confirm|open it|do it|go ahead)\b/i
const NO = /^(no|nope|cancel|stop|don.t)\b/i
const isShort = (text: string) => text.trim().split(/\s+/).length <= 4

export function VoiceWindow() {
  const t = useText()
  const listener = useListener()
  const [heard, setHeard] = useState('')
  const [question, setQuestion] = useState('')
  const [reply, setReply] = useState<Message | null>(null)
  const [problem, setProblem] = useState<Key | null>(null)
  const conversation = useRef<number | null>(null)
  const pending = useRef<Action[]>([])
  const abort = useRef<AbortController | null>(null)

  async function settle(approved: boolean): Promise<Message> {
    const actions = await Promise.all(pending.current.map((action) =>
      api.post<Action>(`/actions/${action.id}`, { approved }).catch(() => ({ ...action, status: 'failed' as const }))
    ))
    pending.current = []
    const failed = actions.some((action) => action.status === 'failed')
    const message: Message = {
      id: -Date.now(), role: 'assistant', content: failed ? 'That could not be opened.' : approved ? 'Done.' : 'Okay, cancelled.', meta: { actions }
    }
    setReply(message)
    return message
  }

  async function ask(text: string): Promise<Message | null> {
    setQuestion(text)
    if (pending.current.length && isShort(text) && YES.test(text)) return settle(true)
    if (pending.current.length && isShort(text) && NO.test(text)) return settle(false)
    pending.current = []
    const controller = new AbortController()
    abort.current = controller
    let answer: Message = { id: -Date.now(), role: 'assistant', content: '', meta: {} }
    const update = (values: Partial<Message>) => {
      answer = { ...answer, ...values }
      setReply(answer)
    }
    setReply(answer)
    try {
      const body = { message: text, conversation_id: conversation.current, mode: 'auto' as const, intent: null, voice: true }
      for await (const event of api.chat(body, controller.signal)) {
        if (event.type === 'conversation') conversation.current = event.id
        else if (event.type === 'token') update({ content: answer.content + event.text })
        else if (event.type === 'action') update({ meta: { ...answer.meta, actions: [...(answer.meta.actions ?? []), event.action] } })
        else if (event.type === 'tasks') update({ meta: { ...answer.meta, tasks: event.tasks } })
        else if (event.type === 'error') {
          update({ error: event.message })
          return null
        } else if (event.type === 'done') {
          pending.current = answer.meta.actions ?? []
          return answer
        }
      }
    } catch (error) {
      if (!controller.signal.aborted) update({ error: (error as Error).message })
    }
    return null
  }

  const voice = useVoiceChat({ listener, onHeard: setHeard, onProblem: setProblem, onAsk: ask })
  const controls = useRef(voice)
  controls.current = voice

  useEffect(() => window.ultron.onVoice((active) => {
    abort.current?.abort()
    controls.current.end()
    if (!active) return
    conversation.current = null
    pending.current = []
    setQuestion('')
    setReply(null)
    controls.current.start()
  }), [])

  useEffect(() => {
    const leave = (event: KeyboardEvent) => event.key === 'Escape' && window.ultron.closeVoice()
    window.addEventListener('keydown', leave)
    return () => window.removeEventListener('keydown', leave)
  }, [])

  const listening = listener.state === 'listening'
  const state = listening ? t('listening') : listener.state === 'transcribing' ? t('transcribing') : voice.talking ? voice.hint : ''
  const waiting = reply?.meta.actions?.some((action) => action.status === 'pending')

  return (
    <div className="flex h-full flex-col border border-line bg-canvas">
      <header className="drag flex h-12 shrink-0 items-center gap-3 px-4">
        <Logo size={20} />
        <span ref={listener.meter} className={`wave ${listening ? 'text-device' : 'text-soft'}`} aria-hidden="true">
          {[0.6, 1, 0.75].map((share) => <i key={share} style={{ '--share': share } as CSSProperties} />)}
        </span>
        <p aria-live="polite" className="min-w-0 flex-1 truncate text-sm text-soft">{state}</p>
        {voice.speaking && <IconButton label={t('interrupt')} onClick={voice.interrupt}><Mic size={16} /></IconButton>}
        <IconButton label={t('openInApp')} onClick={() => window.ultron.showConversation(conversation.current)}><ExternalLink size={15} /></IconButton>
        <IconButton label={t('close')} onClick={() => window.ultron.closeVoice()}><X size={16} /></IconButton>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
        <p className="selectable text-lg leading-snug font-medium">{heard || question}</p>
        {reply && !heard && (
          <div className="mt-3">
            {(reply.meta.tasks?.length ?? 0) > 1 && <TaskList tasks={reply.meta.tasks!} />}
            {reply.content && <Markdown text={reply.content} />}
            {reply.meta.actions?.map((action) => <ActionCard key={`${action.id}-${action.status}`} initial={action} />)}
            {waiting && <p className="mt-2 text-[13px] text-soft">{t('sayConfirm')}</p>}
            {reply.error && <p role="alert" className="text-sm text-danger">{reply.error}</p>}
          </div>
        )}
        {problem && <p role="alert" className="mt-2 text-sm text-danger">{t(problem)}</p>}
        {!voice.talking && <Button className="mt-3" onClick={voice.start}><AudioLines size={16} />{t('voiceChat')}</Button>}
      </div>
    </div>
  )
}
