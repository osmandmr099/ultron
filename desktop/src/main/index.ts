import { spawn, type ChildProcess } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { existsSync } from 'node:fs'
import { createServer, type AddressInfo } from 'node:net'
import { join } from 'node:path'
import { app, BrowserWindow, dialog, globalShortcut, ipcMain, Menu, Notification, screen, session, shell, Tray } from 'electron'

const token = randomBytes(32).toString('hex')
const colors = {
  dark: { color: '#15171a', symbolColor: '#a4a7ab' },
  light: { color: '#fcfcfb', symbolColor: '#55585c' }
}

const words = {
  en: { open: 'Open Ultron', talk: 'Talk', quit: 'Quit', hidden: 'Ultron is still running here. Quit from this icon.' },
  tr: { open: 'Ultron’u aç', talk: 'Konuş', quit: 'Çık', hidden: 'Ultron burada çalışmaya devam ediyor. Bu simgeden çıkabilirsin.' }
}

let window: BrowserWindow | null = null
let voice: BrowserWindow | null = null
let tray: Tray | null = null
let folder = folderFrom(process.argv)
let preferences = { shortcut: '', tray: true, language: 'en' as 'en' | 'tr' }
let shortcutWorks = true
let voiceReady = false
let quitting = false
let explained = false
let backend: ChildProcess | null = null
let connection: Promise<{ port: number; token: string }>

function folderFrom(args: string[]): string | null {
  const flag = args.indexOf('--open-folder')
  return flag >= 0 && args[flag + 1] ? args[flag + 1] : null
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address() as AddressInfo
      server.close(() => resolve(port))
    })
  })
}

function backendCommand(): { file: string; args: string[]; cwd: string } {
  if (app.isPackaged) {
    const cwd = join(process.resourcesPath, 'backend')
    return { file: join(cwd, 'ultron-backend.exe'), args: [], cwd }
  }
  const cwd = join(app.getAppPath(), '..', 'backend')
  const local = join(cwd, '.venv', 'Scripts', 'python.exe')
  return { file: existsSync(local) ? local : 'python', args: ['run.py'], cwd }
}

async function startBackend(): Promise<{ port: number; token: string }> {
  const port = await freePort()
  const { file, args, cwd } = backendCommand()
  let failed = false
  backend = spawn(file, args, {
    cwd,
    windowsHide: true,
    stdio: ['ignore', 'ignore', app.isPackaged ? 'ignore' : 'inherit'],
    env: { ...process.env, ULTRON_PORT: String(port), ULTRON_TOKEN: token, ULTRON_PARENT: String(process.pid) }
  })
  backend.once('error', () => (failed = true))
  backend.once('exit', () => (failed = true))

  for (let attempt = 0; attempt < 240 && !failed; attempt++) {
    try {
      const response = await fetch(`http://127.0.0.1:${port}/settings`, { headers: { 'X-Ultron-Token': token } })
      if (response.ok) return { port, token }
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 250))
    }
  }
  throw new Error('The Ultron service could not start.')
}

function openExternal(url: string): void {
  if (/^https?:\/\//i.test(url)) void shell.openExternal(url)
}

function createWindow(): void {
  window = new BrowserWindow({
    width: 1240,
    height: 820,
    minWidth: 760,
    minHeight: 560,
    show: false,
    backgroundColor: colors.dark.color,
    titleBarStyle: 'hidden',
    titleBarOverlay: { ...colors.dark, height: 44 },
    webPreferences: { preload: join(__dirname, '../preload/index.js'), backgroundThrottling: false }
  })
  window.once('ready-to-show', () => window?.show())
  window.on('closed', () => {
    window = null
    if (!tray) app.quit()
  })
  window.webContents.setWindowOpenHandler(({ url }) => {
    openExternal(url)
    return { action: 'deny' }
  })
  window.webContents.on('will-navigate', (event) => event.preventDefault())

  window.on('close', (event) => {
    if (quitting || !tray) return
    event.preventDefault()
    window?.hide()
    if (!explained) tray.displayBalloon({ title: 'Ultron', content: words[preferences.language].hidden })
    explained = true
  })
  load(window)
}

function load(target: BrowserWindow, hash = ''): void {
  if (process.env.ELECTRON_RENDERER_URL) void target.loadURL(`${process.env.ELECTRON_RENDERER_URL}#${hash}`)
  else void target.loadFile(join(__dirname, '../renderer/index.html'), { hash })
}

function showWindow(): void {
  if (!window) return createWindow()
  if (window.isMinimized()) window.restore()
  window.show()
  window.focus()
}

function sendFolder(): void {
  if (folder) window?.webContents.send('folder', folder)
  folder = null
}

function toggleVoice(): void {
  if (voice?.isVisible()) return closeVoice()
  if (!voice) {
    voiceReady = false
    voice = new BrowserWindow({
      width: 460,
      height: 300,
      show: false,
      frame: false,
      resizable: false,
      maximizable: false,
      minimizable: false,
      skipTaskbar: true,
      alwaysOnTop: true,
      backgroundColor: colors.dark.color,
      webPreferences: { preload: join(__dirname, '../preload/index.js') }
    })
    voice.on('closed', () => (voice = null))
    voice.webContents.setWindowOpenHandler(({ url }) => {
      openExternal(url)
      return { action: 'deny' }
    })
    voice.webContents.on('will-navigate', (event) => event.preventDefault())
    load(voice, 'voice')
  }
  const { workArea } = screen.getDisplayNearestPoint(screen.getCursorScreenPoint())
  voice.setPosition(Math.round(workArea.x + (workArea.width - 460) / 2), workArea.y + workArea.height - 324)
  voice.show()
  voice.focus()
  if (voiceReady) voice.webContents.send('voice', true)
}

function closeVoice(): void {
  voice?.webContents.send('voice', false)
  voice?.hide()
}

function quit(): void {
  quitting = true
  app.quit()
}

function configure(values: typeof preferences): boolean {
  if (values.shortcut !== preferences.shortcut) {
    globalShortcut.unregisterAll()
    shortcutWorks = values.shortcut === 'off' || globalShortcut.register(values.shortcut, toggleVoice)
  }
  if (values.language !== preferences.language && voice) {
    voice.destroy()
    voice = null
  }
  preferences = values
  if (!values.tray) {
    tray?.destroy()
    tray = null
    return shortcutWorks
  }
  if (!tray) {
    tray = new Tray(app.isPackaged ? join(process.resourcesPath, 'icon.png') : join(app.getAppPath(), 'build', 'icon.png'))
    tray.setToolTip('Ultron')
    tray.on('click', showWindow)
  }
  const text = words[values.language]
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: text.open, click: showWindow },
    { label: text.talk, click: toggleVoice },
    { type: 'separator' },
    { label: text.quit, click: quit }
  ]))
  return shortcutWorks
}

if (!app.requestSingleInstanceLock({ folder })) {
  app.quit()
} else {
  app.on('second-instance', (_event, _args, _directory, data) => {
    const wanted = (data as { folder?: unknown } | null)?.folder
    if (typeof wanted === 'string') folder = wanted
    showWindow()
    sendFolder()
  })

  void app.whenReady().then(() => {
    app.setAppUserModelId('com.ultron.assistant')
    session.defaultSession.setPermissionRequestHandler((_contents, permission, callback) => {
      callback(permission === 'media' || permission === 'clipboard-sanitized-write')
    })
    connection = startBackend()
    connection.catch(() => undefined)
    createWindow()
  })

  ipcMain.handle('connection', () => connection)
  ipcMain.on('theme', (_event, theme: 'dark' | 'light') => {
    window?.setTitleBarOverlay({ ...(colors[theme] ?? colors.dark), height: 44 })
  })
  ipcMain.on('notify', (_event, title: string, body: string) => {
    const notification = new Notification({ title: String(title), body: String(body) })
    notification.on('click', showWindow)
    notification.show()
  })
  ipcMain.handle('choose-folder', async () => {
    const result = await dialog.showOpenDialog(window!, { properties: ['openDirectory'] })
    return result.canceled ? null : result.filePaths[0]
  })
  ipcMain.handle('configure', (_event, values: typeof preferences) => configure(values))
  ipcMain.on('listening', (event, channel: string) => {
    if (channel === 'folder' && event.sender === window?.webContents) sendFolder()
    if (channel === 'voice' && event.sender === voice?.webContents) {
      voiceReady = true
      if (voice.isVisible()) voice.webContents.send('voice', true)
    }
  })
  ipcMain.on('close-voice', closeVoice)
  ipcMain.on('show-conversation', (_event, id: number | null) => {
    closeVoice()
    showWindow()
    window?.webContents.send('conversation', id)
  })

  app.on('before-quit', () => (quitting = true))
  app.on('will-quit', () => globalShortcut.unregisterAll())
  app.on('window-all-closed', () => app.quit())
  app.on('quit', () => backend?.kill())
}
