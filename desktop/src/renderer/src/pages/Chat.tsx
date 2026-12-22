import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Composer } from '../components/Composer'
import { Logo } from '../components/Logo'
import { MessageView } from '../components/MessageView'
import { useText, type Key } from '../i18n'
import { speak, stopSpeaking } from '../speech'
import type { CodeIntent, Memory, Message, Mode } from '../types'

const examples: { key: Key; message: string }[] = [
  { key: 'try1', message: 'Show me today’s software news' },
  { key: 'try2', message: 'Remind me to push my code in 30 minutes' },
  { key: 'try3', message: 'Explain async and await with an example' },
  { key: 'try4', message: 'Open Visual Studio Code' }
]

interface Props {
  conversation: number | null
  speakReplies: boolean
  onCreated: (id: number) => void
  onChanged: () => void
}

export function Chat({ conversation, speakReplies, onCreated, onChanged }: Props) {
  const t = useText()
  const [messages, setMessages] = useState<Message[]>([])
  const [live, setLive] = useState<Key | null>(null)
  const [remembered, setRemembered] = useState<Memory[]>([])
  const id = useRef<number | null>(null)
  const abort = useRef<AbortController | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)

  useEffect(() => {
    if (conversation === id.current && conversation !== null) return
    abort.current?.abort()
    abort.current = null
    id.current = conversation
    pinned.current = true
    setMessages([])
    setRemembered([])
    setLive(null)
    stopSpeaking()
    if (conversation !== null) {
      void api.get<Message[]>(`/conversations/${conversation}`).then((rows) => {
        if (id.current === conversation) setMessages(rows)
      })
    }
  }, [conversation])

  useEffect(() => {
    if (pinned.current) scroller.current?.scrollTo({ top: scroller.current.scrollHeight })
  }, [messages, live, remembered])

  function send(text: string, mode: Mode, intent: CodeIntent | null, handsFree = false): Promise<Message | null> {
    return new Promise((resolve) => void run(text, mode, intent, handsFree, resolve))
  }

  async function run(text: string, mode: Mode, intent: CodeIntent | null, handsFree: boolean, finish: (reply: Message | null) => void) {
    stopSpeaking()
    const controller = new AbortController()
    abort.current?.abort()
    abort.current = controller
    pinned.current = true
    setRemembered([])
    setLive('thinking')

    let reply: Message = { id: -Date.now(), role: 'assistant', content: '', meta: {} }
    const question: Message = { id: reply.id - 1, role: 'user', content: text, meta: {} }
    setMessages((before) => [...before, question, reply])

    const update = (change: Partial<Message>) => {
      reply = { ...reply, ...change }
      if (abort.current === controller) setMessages((before) => [...before.slice(0, -1), reply])
    }

    try {
      const body = { message: text, conversation_id: id.current, mode, intent, voice: handsFree }
      for await (const event of api.chat(body, controller.signal)) {
        if (controller.signal.aborted) break
        if (event.type === 'conversation' && id.current === null) {
          id.current = event.id
          onCreated(event.id)
        } else if (event.type === 'route') {
          update({ meta: { ...reply.meta, route: event.route, model: event.model } })
          setLive('writing')
        } else if (event.type === 'status') setLive(event.status)
        else if (event.type === 'token') update({ content: reply.content + event.text })
        else if (event.type === 'action') update({ meta: { ...reply.meta, actions: [...(reply.meta.actions ?? []), event.action] } })
        else if (event.type === 'tasks') update({ meta: { ...reply.meta, tasks: event.tasks } })
        else if (event.type === 'memory') setRemembered((before) => [...before, event.memory])
        else if (event.type === 'error') {
          update({ error: event.message })
          setLive(null)
        } else if (event.type === 'done') {
          setLive(null)
          onChanged()
          finish(reply)
          if (speakReplies && !handsFree) speak(reply.id, reply.content).catch(() => undefined)
        }
      }
    } catch (error) {
      if (controller.signal.aborted) update({ meta: { ...reply.meta, stopped: true } })
      else update({ error: (error as Error).message })
    }
    finish(null)
    if (abort.current === controller) setLive(null)
  }

  const composer = <Composer busy={live !== null} onSend={send} onStop={() => abort.current?.abort()} />
  const empty = messages.length === 0 && conversation === null

  return (
    <div className="flex h-full flex-col">
      <div
        ref={scroller}
        className={empty ? 'flex-1' : 'min-h-0 flex-1 overflow-y-auto'}
        onScroll={(event) => {
          const box = event.currentTarget
          pinned.current = box.scrollHeight - box.scrollTop - box.clientHeight < 60
        }}
      >
        {!empty && (
          <div className="mx-auto max-w-3xl space-y-8 px-8 pt-4 pb-10">
            {messages.map((message, index) => (
              <MessageView key={message.id} message={message} live={index === messages.length - 1 ? live : null} />
            ))}
            {remembered.map((item) => (
              <p key={item.id} className="text-[13px] text-soft">
                <span className="font-medium text-ink">{t('remembered')}</span> {item.content}
              </p>
            ))}
          </div>
        )}
        {empty && (
          <div className="mx-auto flex h-full max-w-3xl flex-col items-center justify-end px-8 pb-8">
            <Logo size={52} />
            <h1 className="mt-5 text-3xl font-semibold tracking-tight">{t('greeting')}</h1>
          </div>
        )}
      </div>
      <div className="mx-auto w-full max-w-3xl px-8 pb-6">{composer}</div>
      {empty && (
        <div className="mx-auto grid w-full max-w-3xl flex-1 grid-cols-2 content-start gap-x-3 gap-y-1 px-8">
          {examples.map(({ key, message }) => (
            <button
              type="button"
              key={key}
              className="rounded-lg px-3 py-2 text-left text-sm text-soft transition hover:bg-hover hover:text-ink"
              onClick={() => send(message, 'auto', null)}
            >
              {t(key)}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
