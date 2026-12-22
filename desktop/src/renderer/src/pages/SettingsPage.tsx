import { useState, type FormEvent, type ReactNode } from 'react'
import { api } from '../api'
import { Button, PageFrame } from '../components/ui'
import { useText, type Key } from '../i18n'
import { speak } from '../speech'
import type { Settings, Status } from '../types'

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-8 py-4">
      <div>
        <p className="font-medium">{label}</p>
        {hint && <p className="text-sm text-soft">{hint}</p>}
      </div>
      {children}
    </div>
  )
}

const field = 'h-9 w-60 shrink-0 rounded-lg border border-line bg-raised px-3 text-sm'

interface Props {
  settings: Settings
  status: Status | null
  shortcutFree: boolean
  onChange: (values: Partial<Settings>) => void
  onKeySaved: () => void
}

export function SettingsPage({ settings, status, shortcutFree, onChange, onKeySaved }: Props) {
  const t = useText()
  const [key, setKey] = useState('')
  const [cloudModel, setCloudModel] = useState(settings.cloud_model)
  const models = [...new Set([settings.local_model, ...(status?.local_models ?? [])])]
  const toggles: [Key, 'speak_replies' | 'auto_digest' | 'learn_memories' | 'keep_in_tray'][] = [
    ['speakReplies', 'speak_replies'],
    ['autoDigest', 'auto_digest'],
    ['learnMemories', 'learn_memories'],
    ['keepInTray', 'keep_in_tray']
  ]
  const state = (ready?: boolean) => t(ready ? 'ready' : 'notReady')

  async function saveKey(event: FormEvent) {
    event.preventDefault()
    await api.put('/api-key', { key })
    setKey('')
    onKeySaved()
  }

  return (
    <PageFrame title={t('settings')}>
      <div className="divide-y divide-line">
        <Row label={t('language')} hint={t('languageHint')}>
          <select aria-label={t('language')} className={field} value={settings.language} onChange={(event) => onChange({ language: event.target.value as 'en' | 'tr' })}>
            <option value="en">English</option>
            <option value="tr">Türkçe</option>
          </select>
        </Row>
        <Row label={t('theme')}>
          <select aria-label={t('theme')} className={field} value={settings.theme} onChange={(event) => onChange({ theme: event.target.value as 'dark' | 'light' })}>
            <option value="dark">{t('dark')}</option>
            <option value="light">{t('light')}</option>
          </select>
        </Row>
        <Row label={`${t('localModel')} (${state(status?.local_ready)})`} hint={t('localHint')}>
          <select aria-label={t('localModel')} className={field} value={settings.local_model} onChange={(event) => onChange({ local_model: event.target.value })}>
            {models.map((model) => <option key={model}>{model}</option>)}
          </select>
        </Row>
        <Row label={`${t('cloudModel')} (${state(status?.cloud_ready)})`} hint={t('cloudHint')}>
          <input
            aria-label={t('cloudModel')}
            className={field}
            value={cloudModel}
            onChange={(event) => setCloudModel(event.target.value)}
            onBlur={() => cloudModel.trim() ? onChange({ cloud_model: cloudModel.trim() }) : setCloudModel(settings.cloud_model)}
          />
        </Row>
        <Row label={t('apiKey')} hint={t(settings.has_api_key ? 'apiKeySaved' : 'apiKeyHint')}>
          <form className="flex w-60 shrink-0 gap-2" onSubmit={saveKey}>
            <input
              type="password"
              autoComplete="off"
              aria-label={t('apiKey')}
              className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-raised px-3 text-sm"
              value={key}
              onChange={(event) => setKey(event.target.value)}
            />
            <Button type="submit" disabled={!key.trim()}>{t('save')}</Button>
          </form>
        </Row>
        <Row label={t('voiceName')} hint={t('voiceHint')}>
          <select
            aria-label={t('voiceName')}
            className={field}
            value={settings.voice}
            onChange={(event) => {
              onChange({ voice: event.target.value })
              speak('sample', 'Hello, I am Ultron. This is how I sound.', event.target.value).catch(() => undefined)
            }}
          >
            {(['af_heart', 'am_michael', 'bf_emma', 'bm_george'] as const).map((id) => <option key={id} value={id}>{t(id)}</option>)}
          </select>
        </Row>
        <Row label={t('dictation')} hint={t('dictationHint')}>
          <select aria-label={t('dictation')} className={field} value={settings.dictation_model} onChange={(event) => onChange({ dictation_model: event.target.value })}>
            {(['base.en', 'small.en'] as const).map((id) => <option key={id} value={id}>{t(id)}</option>)}
          </select>
        </Row>
        <Row label={t('shortcut')} hint={t(shortcutFree ? 'shortcutHint' : 'shortcutTaken')}>
          <select aria-label={t('shortcut')} className={field} value={settings.voice_shortcut} onChange={(event) => onChange({ voice_shortcut: event.target.value })}>
            {['Alt+Space', 'Control+Shift+Space', 'Alt+Shift+U'].map((keys) => <option key={keys} value={keys}>{keys.replace('Control', 'Ctrl').replaceAll('+', ' + ')}</option>)}
            <option value="off">{t('shortcutOff')}</option>
          </select>
        </Row>
        {toggles.map(([label, name]) => {
          const on = settings[name] === 'true'
          return (
            <Row key={name} label={t(label)}>
              <button
                type="button"
                role="switch"
                aria-checked={on}
                aria-label={t(label)}
                className={`h-6 w-10 shrink-0 rounded-full p-0.5 transition ${on ? 'bg-ink' : 'bg-line'}`}
                onClick={() => onChange({ [name]: String(!on) })}
              >
                <span className={`block size-5 rounded-full bg-canvas transition ${on ? 'translate-x-4' : ''}`} />
              </button>
            </Row>
          )
        })}
      </div>
    </PageFrame>
  )
}
