export type Mode = 'auto' | 'local' | 'cloud'
export type CodeIntent = 'debug' | 'generate' | 'explain'
export type Target = 'local' | 'cloud'
export type Page = 'chat' | 'project' | 'digest' | 'memory' | 'tasks' | 'lab' | 'settings'

export interface Route {
  target: 'local' | 'cloud'
  intent: string
  complexity: string
  private: boolean
  reason: string
}

export interface Action {
  id: number
  kind: string
  label: string
  target: string
  status: 'pending' | 'running' | 'done' | 'cancelled' | 'failed'
}

export interface Task {
  kind: 'action' | 'question'
  text: string
  state: 'waiting' | 'running' | 'done'
}

export interface Meta {
  route?: Route
  model?: string
  actions?: Action[]
  tasks?: Task[]
  stopped?: boolean
}

export interface Message {
  id: number
  role: 'user' | 'assistant'
  content: string
  meta: Meta
  error?: string
}

export interface Conversation {
  id: number
  title: string
  updated_at: string
}

export interface Memory {
  id: number
  content: string
  category: string
  private: number
  created_at: string
}

export interface Note {
  id: number
  content: string
  created_at: string
}

export interface Reminder extends Note {
  due_at: string
  delivered: number
}

export interface Digest {
  day: string
  overview: string
  model: string
  items: { title: string; url: string; source: string; category: string; summary: string; why: string }[]
}

export interface Status {
  local_ready: boolean
  local_models: string[]
  local_model: string
  cloud_ready: boolean
  cloud_model: string
}

export interface Settings {
  language: 'en' | 'tr'
  theme: 'dark' | 'light'
  local_model: string
  cloud_model: string
  speak_replies: string
  voice: string
  dictation_model: string
  auto_digest: string
  learn_memories: string
  keep_in_tray: string
  voice_shortcut: string
  has_api_key: boolean
}

export type FindingKind = 'error' | 'missing' | 'suggestion'

export interface Finding {
  id: number
  file: string
  line: number
  kind: FindingKind
  title: string
  detail: string
}

export interface Project {
  name: string
  path: string
  files: string[]
  findings: Finding[]
  can_undo: boolean
}

export interface ProjectStep {
  action: 'edit' | 'create'
  file: string
  count: number
  state: 'waiting' | 'running' | 'done' | 'already' | 'unchanged' | 'failed'
}

export type ProjectEvent =
  | { type: 'model'; model: string }
  | { type: 'reading'; file: string; index: number; total: number }
  | { type: 'finding'; finding: Finding }
  | { type: 'note'; file: string; note: string }
  | { type: 'file_error'; file: string; message: string }
  | { type: 'plan'; steps: Omit<ProjectStep, 'state'>[] }
  | { type: 'step'; index: number; state: ProjectStep['state']; message?: string }
  | { type: 'change'; file: string; before: string; after: string }
  | { type: 'verifying'; files: string[] }
  | { type: 'checkpoint'; checkpoint: string | null; files: string[] }
  | { type: 'token'; text: string }
  | { type: 'error'; message: string }
  | { type: 'done'; files: string[]; findings: Finding[]; can_undo: boolean }

export type ChatEvent =
  | { type: 'conversation'; id: number }
  | { type: 'route'; route: Route; model: string }
  | { type: 'status'; status: 'analyzing' | 'reading_news' }
  | { type: 'token'; text: string }
  | { type: 'action'; action: Action }
  | { type: 'tasks'; tasks: Task[] }
  | { type: 'memory'; memory: Memory }
  | { type: 'done'; message_id: number }
  | { type: 'error'; message: string }
