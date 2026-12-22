import { Check, Circle, Copy, LoaderCircle, Lock, Square, Volume2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { useText, type Key } from '../i18n'
import { speak, stopSpeaking, usePlayback } from '../speech'
import type { Action, Message, Task } from '../types'
import { Markdown } from './Markdown'
import { Button, IconButton } from './ui'

const taskIcons = { waiting: Circle, running: LoaderCircle, done: Check }

export function TaskList({ tasks }: { tasks: Task[] }) {
  return (
    <ol className="mb-3 space-y-1">
      {tasks.map((task, index) => {
        const Icon = taskIcons[task.state]
        return (
          <li key={index} className={`flex items-start gap-2 text-sm ${task.state === 'waiting' ? 'text-soft' : ''}`}>
            <Icon size={14} className={`mt-1 shrink-0 ${task.state === 'waiting' ? '' : 'text-device'} ${task.state === 'running' ? 'animate-spin' : ''}`} />
            {task.text}
          </li>
        )
      })}
    </ol>
  )
}

export function ActionCard({ initial }: { initial: Action }) {
  const t = useText()
  const [action, setAction] = useState(initial)
  const [sending, setSending] = useState(false)

  async function resolve(approved: boolean) {
    setSending(true)
    try {
      setAction({ ...action, ...(await api.post<Action>(`/actions/${action.id}`, { approved })) })
    } catch {
      setAction({ ...action, status: 'failed' })
    }
    setSending(false)
  }

  return (
    <div className="mt-3 flex max-w-md items-center gap-3 rounded-xl border border-line bg-raised p-3 pl-4">
      <span className="min-w-0 flex-1 truncate font-medium">{action.label}</span>
      {action.status === 'pending' ? (
        <>
          <Button disabled={sending} onClick={() => resolve(false)}>{t('cancel')}</Button>
          <Button primary disabled={sending} onClick={() => resolve(true)}>{t('open')}</Button>
        </>
      ) : (
        <span className="text-sm text-soft">{t(`status_${action.status}` as Key)}</span>
      )}
    </div>
  )
}

export function MessageView({ message, live }: { message: Message; live?: Key | null }) {
  const t = useText()
  const [copied, setCopied] = useState(false)
  const [voiceProblem, setVoiceProblem] = useState(false)
  const playback = usePlayback()
  const { route, model, actions, tasks, stopped } = message.meta

  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="selectable max-w-[80%] rounded-2xl rounded-br-md bg-hover px-4 py-2.5 break-words whitespace-pre-wrap">{message.content}</div>
      </div>
    )
  }

  async function copy() {
    await navigator.clipboard.writeText(message.content)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  const reading = playback.id === message.id

  function toggleReading() {
    setVoiceProblem(false)
    if (reading) stopSpeaking()
    else speak(message.id, message.content).catch(() => setVoiceProblem(true))
  }

  const local = route?.target === 'local'
  return (
    <article className="group">
      {route && (
        <p className="mb-2 flex flex-wrap items-center gap-x-2 text-[13px] text-soft">
          <span className={`flex items-center gap-1.5 font-medium ${local ? 'text-device' : 'text-cloud'}`}>
            {route.private ? <Lock size={12} /> : <i className="size-2 rounded-full bg-current" />}
            {t(local ? 'onDevice' : 'inCloud')}
          </span>
          <span>{model}</span>
          <span>{t(`reason_${route.reason}` as Key)}</span>
          {stopped && <span>{t('stopped')}</span>}
        </p>
      )}
      {tasks && tasks.length > 1 && <TaskList tasks={tasks} />}
      {message.content && <Markdown text={message.content} />}
      {live && !message.content && <p className="pulse text-soft">{t(live)}</p>}
      {actions?.map((action) => <ActionCard key={action.id} initial={action} />)}
      {message.error && <p role="alert" className="selectable mt-2 text-sm text-danger">{message.error}</p>}
      {message.content && !live && (
        <div className="mt-1.5 -ml-2 flex items-center">
          <IconButton label={t(copied ? 'copied' : 'copy')} onClick={copy}>{copied ? <Check size={15} /> : <Copy size={15} />}</IconButton>
          <IconButton label={t(reading ? 'stopSpeaking' : 'speak')} onClick={toggleReading} className={reading ? 'text-ink' : ''}>
            {reading ? <Square size={12} fill="currentColor" /> : <Volume2 size={16} />}
          </IconButton>
          {reading && playback.phase !== 'speaking' && (
            <span className="ml-1 text-[13px] text-soft">
              {playback.phase === 'downloading' ? `${t('downloadingVoice')} ${playback.percent}%` : t('preparingVoice')}
            </span>
          )}
          {voiceProblem && <span role="alert" className="ml-1 text-[13px] text-danger">{t('voiceError')}</span>}
        </div>
      )}
    </article>
  )
}
