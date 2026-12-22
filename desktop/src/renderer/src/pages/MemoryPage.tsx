import { Lock, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../api'
import { Button, IconButton, PageFrame, Problem } from '../components/ui'
import { useText, type Key } from '../i18n'
import type { Memory } from '../types'

export function MemoryPage() {
  const t = useText()
  const [items, setItems] = useState<Memory[] | null>(null)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState('')
  const load = () => api.get<Memory[]>('/memories').then(setItems)

  useEffect(() => void load(), [])

  async function add(event: FormEvent) {
    event.preventDefault()
    if (!text.trim()) return
    try {
      await api.post('/memories', { content: text })
      setText('')
      setProblem('')
    } catch (error) {
      setProblem((error as Error).message)
    }
    void load()
  }

  return (
    <PageFrame title={t('memory')} intro={t('memoryIntro')}>
      <form className="mb-6 flex gap-2" onSubmit={add}>
        <input
          value={text}
          maxLength={300}
          placeholder={t('addMemory')}
          aria-label={t('addMemory')}
          className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-raised px-3 text-sm placeholder:text-soft"
          onChange={(event) => setText(event.target.value)}
        />
        <Button primary type="submit" disabled={!text.trim()}>{t('add')}</Button>
      </form>
      {problem && <Problem>{problem}</Problem>}
      {items?.length === 0 && <p className="text-soft">{t('noMemories')}</p>}
      <ul className="divide-y divide-line">
        {items?.map((item) => (
          <li key={item.id} className="flex items-center gap-4 py-3">
            <span className="w-20 shrink-0 text-[13px] text-soft">{t(`category_${item.category}` as Key)}</span>
            <span className="selectable min-w-0 flex-1 break-words">{item.content}</span>
            {item.private === 1 && <span className="flex items-center gap-1 text-[13px] text-device"><Lock size={12} />{t('privateLabel')}</span>}
            <IconButton label={t('remove')} onClick={() => api.remove(`/memories/${item.id}`).then(load)}><Trash2 size={15} /></IconButton>
          </li>
        ))}
      </ul>
    </PageFrame>
  )
}
