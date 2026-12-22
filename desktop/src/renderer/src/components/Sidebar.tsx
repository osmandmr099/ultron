import { FlaskConical, FolderCode, ListTodo, Newspaper, NotebookText, Settings as SettingsIcon, SquarePen, Trash2 } from 'lucide-react'
import { useText, type Key } from '../i18n'
import type { Conversation, Page, Status } from '../types'
import { Logo } from './Logo'

const pages = [
  { id: 'project', icon: FolderCode },
  { id: 'digest', icon: Newspaper },
  { id: 'memory', icon: NotebookText },
  { id: 'tasks', icon: ListTodo },
  { id: 'lab', icon: FlaskConical }
] as const

interface Props {
  page: Page
  current: number | null
  conversations: Conversation[]
  status: Status | null
  onPage: (page: Page) => void
  onOpen: (id: number | null) => void
  onDelete: (id: number) => void
}

export function Sidebar({ page, current, conversations, status, onPage, onOpen, onDelete }: Props) {
  const t = useText()
  const today = new Date().toDateString()
  const groups: [Key, Conversation[]][] = [
    ['today', conversations.filter((item) => new Date(item.updated_at).toDateString() === today)],
    ['earlier', conversations.filter((item) => new Date(item.updated_at).toDateString() !== today)]
  ]
  const row = 'flex h-9 w-full items-center gap-3 rounded-lg px-2.5 text-left text-sm transition hover:bg-hover'

  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-line bg-rail">
      <div className="drag flex h-11 shrink-0 items-center gap-2.5 px-4 font-semibold tracking-tight">
        <Logo size={19} />
        Ultron
      </div>
      <nav className="space-y-0.5 px-2 pt-2">
        <button type="button" className={`${row} ${page === 'chat' && current === null ? 'bg-hover' : ''}`} onClick={() => onOpen(null)}>
          <SquarePen size={16} className="text-soft" />
          {t('newChat')}
        </button>
        {pages.map(({ id, icon: Icon }) => (
          <button type="button" key={id} className={`${row} ${page === id ? 'bg-hover' : ''}`} onClick={() => onPage(id)}>
            <Icon size={16} className="text-soft" />
            {t(id)}
          </button>
        ))}
      </nav>

      <div className="mt-5 min-h-0 flex-1 overflow-y-auto px-2">
        {conversations.length === 0 && <p className="px-2.5 text-sm text-soft">{t('noChats')}</p>}
        {groups.map(([label, items]) => items.length > 0 && (
          <section key={label} className="mb-4">
            <h2 className="px-2.5 pb-1 text-xs font-medium text-soft">{t(label)}</h2>
            {items.map((item) => (
              <div key={item.id} className={`group flex items-center rounded-lg hover:bg-hover ${page === 'chat' && current === item.id ? 'bg-hover' : ''}`}>
                <button type="button" className="h-8.5 min-w-0 flex-1 truncate px-2.5 text-left text-sm" onClick={() => onOpen(item.id)}>
                  {item.title}
                </button>
                <button
                  type="button"
                  title={t('deleteChat')}
                  aria-label={t('deleteChat')}
                  className="mr-1 grid size-7 shrink-0 place-items-center rounded-md text-soft opacity-0 group-hover:opacity-100 hover:text-danger focus-visible:opacity-100"
                  onClick={() => onDelete(item.id)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </section>
        ))}
      </div>

      <div className="border-t border-line p-2">
        <button type="button" className={`${row} ${page === 'settings' ? 'bg-hover' : ''}`} onClick={() => onPage('settings')}>
          <SettingsIcon size={16} className="text-soft" />
          <span className="flex-1">{t('settings')}</span>
          {status && (
            <span className="flex gap-1.5">
              <i
                title={`${t('local')}: ${t(status.local_ready ? 'ready' : 'notReady')}`}
                className={`size-2 rounded-full ${status.local_ready ? 'bg-device' : 'border border-soft'}`}
              />
              <i
                title={`${t('cloud')}: ${t(status.cloud_ready ? 'ready' : 'notReady')}`}
                className={`size-2 rounded-full ${status.cloud_ready ? 'bg-cloud' : 'border border-soft'}`}
              />
            </span>
          )}
        </button>
      </div>
    </aside>
  )
}
