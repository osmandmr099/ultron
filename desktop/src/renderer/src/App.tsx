import { PanelLeft } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { Logo } from './components/Logo'
import { Sidebar } from './components/Sidebar'
import { IconButton } from './components/ui'
import { LanguageContext, useText } from './i18n'
import { Chat } from './pages/Chat'
import { DigestPage } from './pages/DigestPage'
import { LabPage } from './pages/LabPage'
import { MemoryPage } from './pages/MemoryPage'
import { ProjectPage } from './pages/ProjectPage'
import { SettingsPage } from './pages/SettingsPage'
import { TasksPage } from './pages/TasksPage'
import { VoiceWindow } from './pages/VoiceWindow'
import type { Conversation, Digest, Page, Reminder, Settings, Status } from './types'

const overlay = location.hash === '#voice'

function Startup({ failed }: { failed: boolean }) {
  const t = useText()
  return (
    <div className="drag flex h-full flex-col items-center justify-center gap-5 px-8 text-center">
      <Logo size={52} />
      <p className={failed ? 'text-danger' : 'pulse text-soft'}>{t(failed ? 'notConnected' : 'starting')}</p>
    </div>
  )
}

export function App() {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    api.get<Settings>('/settings').then(setSettings).catch(() => setFailed(true))
  }, [])

  useEffect(() => {
    if (!settings) return
    document.documentElement.dataset.theme = settings.theme
    document.documentElement.lang = settings.language
    if (!overlay) window.ultron.setTheme(settings.theme)
  }, [settings])

  return (
    <LanguageContext.Provider value={settings?.language ?? 'en'}>
      {!settings ? <Startup failed={failed} /> : overlay ? <VoiceWindow /> : <Workspace settings={settings} onSettings={setSettings} />}
    </LanguageContext.Provider>
  )
}

function Workspace({ settings, onSettings }: { settings: Settings; onSettings: (settings: Settings) => void }) {
  const t = useText()
  const [page, setPage] = useState<Page>('chat')
  const [sidebar, setSidebar] = useState(true)
  const [status, setStatus] = useState<Status | null>(null)
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [current, setCurrent] = useState<number | null>(null)
  const [chatKey, setChatKey] = useState(0)
  const [digest, setDigest] = useState<Digest | null>(null)
  const [digestLoading, setDigestLoading] = useState(false)
  const [digestProblem, setDigestProblem] = useState('')
  const [shortcutFree, setShortcutFree] = useState(true)
  const [folder, setFolder] = useState<{ path: string; turn: number } | null>(null)
  const checkedDigest = useRef(false)

  const loadConversations = useCallback(() => void api.get<Conversation[]>('/conversations').then(setConversations), [])
  const loadStatus = useCallback(() => void api.get<Status>('/status').then(setStatus).catch(() => setStatus(null)), [])

  const createDigest = useCallback(async (refresh: boolean) => {
    setDigestLoading(true)
    setDigestProblem('')
    try {
      setDigest(await api.post<Digest>(`/digest?refresh=${refresh}`))
    } catch (error) {
      setDigestProblem((error as Error).message)
    }
    setDigestLoading(false)
  }, [])

  useEffect(() => {
    loadConversations()
    loadStatus()
    const timer = setInterval(loadStatus, 20000)
    return () => clearInterval(timer)
  }, [loadConversations, loadStatus])

  useEffect(() => {
    if (checkedDigest.current || !status) return
    checkedDigest.current = true
    void api.get<Digest | null>('/digest').then((saved) => {
      if (saved) setDigest(saved)
      else if (settings.auto_digest === 'true' && (status.local_ready || status.cloud_ready)) void createDigest(false)
    })
  }, [status, settings.auto_digest, createDigest])

  useEffect(() => {
    const check = () => void api.post<Reminder[]>('/reminders/due').then((due) => {
      due.forEach((item) => window.ultron.notify(t('reminderTitle'), item.content))
    }).catch(() => undefined)
    check()
    const timer = setInterval(check, 10000)
    return () => clearInterval(timer)
  }, [t])

  useEffect(() => {
    void window.ultron.configure({ shortcut: settings.voice_shortcut, tray: settings.keep_in_tray === 'true', language: settings.language }).then(setShortcutFree)
  }, [settings.voice_shortcut, settings.keep_in_tray, settings.language])

  useEffect(() => window.ultron.onFolder((path) => {
    setFolder({ path, turn: Date.now() })
    setSidebar(false)
    setPage('project')
  }), [])

  useEffect(() => window.ultron.onConversation((id) => {
    loadConversations()
    if (id === null) return
    setCurrent(id)
    setPage('chat')
  }), [loadConversations])

  function openChat(id: number | null) {
    if (id === null) setChatKey((key) => key + 1)
    setCurrent(id)
    setPage('chat')
  }

  async function deleteChat(id: number) {
    await api.remove(`/conversations/${id}`)
    if (id === current) openChat(null)
    loadConversations()
  }

  async function changeSettings(values: Partial<Settings>) {
    onSettings(await api.put<Settings>('/settings', values))
    loadStatus()
  }

  async function reloadKey() {
    onSettings(await api.get<Settings>('/settings'))
    loadStatus()
  }

  return (
    <div className="flex h-full">
      {sidebar && (
        <Sidebar page={page} current={current} conversations={conversations} status={status} onPage={setPage} onOpen={openChat} onDelete={deleteChat} />
      )}
      <main className="flex min-w-0 flex-1 flex-col">
        <div className="drag flex h-11 shrink-0 items-center px-2">
          <IconButton label={t('toggleSidebar')} onClick={() => setSidebar(!sidebar)}><PanelLeft size={17} /></IconButton>
        </div>
        <div className="min-h-0 flex-1">
          <div className={page === 'chat' ? 'h-full' : 'hidden'}>
            <Chat
              key={chatKey}
              conversation={current}
              speakReplies={settings.speak_replies === 'true'}
              onCreated={(id) => {
                setCurrent(id)
                loadConversations()
              }}
              onChanged={loadConversations}
            />
          </div>
          <div className={page === 'project' ? 'h-full' : 'hidden'}><ProjectPage request={folder} theme={settings.theme} /></div>
          {page === 'digest' && <DigestPage digest={digest} loading={digestLoading} problem={digestProblem} onCreate={createDigest} />}
          {page === 'memory' && <MemoryPage />}
          {page === 'tasks' && <TasksPage />}
          {page === 'lab' && <LabPage />}
          {page === 'settings' && <SettingsPage settings={settings} status={status} shortcutFree={shortcutFree} onChange={changeSettings} onKeySaved={reloadKey} />}
        </div>
      </main>
    </div>
  )
}
