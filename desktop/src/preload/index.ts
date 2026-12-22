import { contextBridge, ipcRenderer } from 'electron'

function listen<T>(channel: string, listener: (value: T) => void): () => void {
  const handler = (_event: unknown, value: T) => listener(value)
  ipcRenderer.on(channel, handler)
  ipcRenderer.send('listening', channel)
  return () => ipcRenderer.removeListener(channel, handler)
}

contextBridge.exposeInMainWorld('ultron', {
  connection: () => ipcRenderer.invoke('connection'),
  setTheme: (theme: string) => ipcRenderer.send('theme', theme),
  notify: (title: string, body: string) => ipcRenderer.send('notify', title, body),
  chooseFolder: () => ipcRenderer.invoke('choose-folder'),
  configure: (values: object) => ipcRenderer.invoke('configure', values),
  onFolder: (listener: (path: string) => void) => listen('folder', listener),
  onVoice: (listener: (active: boolean) => void) => listen('voice', listener),
  closeVoice: () => ipcRenderer.send('close-voice'),
  showConversation: (id: number | null) => ipcRenderer.send('show-conversation', id),
  onConversation: (listener: (id: number | null) => void) => listen('conversation', listener)
})
