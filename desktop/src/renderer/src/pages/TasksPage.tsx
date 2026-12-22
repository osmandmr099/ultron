import { Trash2 } from 'lucide-react'
import { useContext, useEffect, useState } from 'react'
import { api } from '../api'
import { IconButton, PageFrame } from '../components/ui'
import { LanguageContext, useText } from '../i18n'
import type { Note, Reminder } from '../types'

export function TasksPage() {
  const t = useText()
  const language = useContext(LanguageContext)
  const [notes, setNotes] = useState<Note[] | null>(null)
  const [reminders, setReminders] = useState<Reminder[] | null>(null)

  function load() {
    void api.get<Note[]>('/notes').then(setNotes)
    void api.get<Reminder[]>('/reminders').then(setReminders)
  }

  useEffect(() => {
    load()
    const timer = setInterval(load, 15000)
    return () => clearInterval(timer)
  }, [])

  const when = (value: string) => new Date(value).toLocaleString(language, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

  return (
    <PageFrame title={t('tasks')}>
      <h2 className="mb-2 font-semibold">{t('reminders')}</h2>
      {reminders?.length === 0 && <p className="text-soft">{t('noReminders')}</p>}
      <ul className="mb-10 divide-y divide-line">
        {reminders?.map((item) => (
          <li key={item.id} className={`flex items-center gap-4 py-3 ${item.delivered ? 'text-soft' : ''}`}>
            <span className="w-32 shrink-0 text-sm tabular-nums">{when(item.due_at)}</span>
            <span className="selectable min-w-0 flex-1 break-words">{item.content}</span>
            {item.delivered === 1 && <span className="text-[13px]">{t('delivered')}</span>}
            <IconButton label={t('remove')} onClick={() => api.remove(`/reminders/${item.id}`).then(load)}><Trash2 size={15} /></IconButton>
          </li>
        ))}
      </ul>
      <h2 className="mb-2 font-semibold">{t('notes')}</h2>
      {notes?.length === 0 && <p className="text-soft">{t('noNotes')}</p>}
      <ul className="divide-y divide-line">
        {notes?.map((item) => (
          <li key={item.id} className="flex items-center gap-4 py-3">
            <span className="w-32 shrink-0 text-sm text-soft tabular-nums">{when(item.created_at)}</span>
            <span className="selectable min-w-0 flex-1 break-words">{item.content}</span>
            <IconButton label={t('remove')} onClick={() => api.remove(`/notes/${item.id}`).then(load)}><Trash2 size={15} /></IconButton>
          </li>
        ))}
      </ul>
    </PageFrame>
  )
}
