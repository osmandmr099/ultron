import { Check, X } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../api'
import { Button, PageFrame, Problem } from '../components/ui'
import { useText } from '../i18n'

type Task = 'router' | 'action'
type Version = 'zero_shot' | 'few_shot' | 'refined'
type Results = Record<Version, { output: string; seconds: number }>

const versions: Version[] = ['zero_shot', 'few_shot', 'refined']
const samples: Record<Task, string> = {
  router: 'How do I set a reminder in a Python script?',
  action: 'remind me about the stand-up tomorrow at quarter past nine'
}

function readJson(text: string): string | null {
  try {
    return JSON.stringify(JSON.parse(text), null, 2)
  } catch {
    return null
  }
}

export function LabPage() {
  const t = useText()
  const [task, setTask] = useState<Task>('router')
  const [message, setMessage] = useState(samples.router)
  const [prompts, setPrompts] = useState<Record<Task, Record<Version, string>> | null>(null)
  const [results, setResults] = useState<Results | null>(null)
  const [running, setRunning] = useState(false)
  const [problem, setProblem] = useState('')

  useEffect(() => void api.get<Record<Task, Record<Version, string>>>('/lab/prompts').then(setPrompts), [])

  async function run(event: FormEvent) {
    event.preventDefault()
    setRunning(true)
    setProblem('')
    try {
      setResults(await api.post<Results>('/lab', { task, message }))
    } catch (error) {
      setProblem((error as Error).message)
    }
    setRunning(false)
  }

  function choose(next: Task) {
    setTask(next)
    setMessage(samples[next])
    setResults(null)
  }

  return (
    <PageFrame title={t('lab')} intro={t('labIntro')}>
      <div className="mb-3 inline-flex rounded-lg bg-rail p-1">
        {(['router', 'action'] as const).map((id) => (
          <button
            type="button"
            key={id}
            aria-pressed={task === id}
            disabled={running}
            className={`h-8 rounded-md px-3 text-sm ${task === id ? 'bg-hover font-medium' : 'text-soft hover:text-ink'}`}
            onClick={() => choose(id)}
          >
            {t(id === 'router' ? 'labRouter' : 'labAction')}
          </button>
        ))}
      </div>
      <form className="mb-8 flex gap-2" onSubmit={run}>
        <input
          value={message}
          maxLength={2000}
          placeholder={t('labPlaceholder')}
          aria-label={t('labPlaceholder')}
          className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-raised px-3 text-sm placeholder:text-soft"
          onChange={(event) => setMessage(event.target.value)}
        />
        <Button primary type="submit" disabled={running || !message.trim()}>{t(running ? 'running' : 'run')}</Button>
      </form>
      {problem && <Problem>{problem}</Problem>}
      <div className="divide-y divide-line border-y border-line">
        {versions.map((version) => {
          const result = results?.[version]
          const parsed = result ? readJson(result.output) : null
          return (
            <section key={version} className="py-5">
              <div className="flex items-center gap-4">
                <h2 className="flex-1 font-semibold">{t(version)}</h2>
                {result && !running && (
                  <>
                    <span className={`flex items-center gap-1.5 text-[13px] ${parsed ? 'text-soft' : 'text-danger'}`}>
                      {parsed ? <Check size={14} /> : <X size={14} />}
                      {t(parsed ? 'validJson' : 'invalidJson')}
                    </span>
                    <span className="text-[13px] text-soft tabular-nums">{result.seconds.toFixed(2)} s</span>
                  </>
                )}
              </div>
              {result && (
                <pre className={`selectable mt-3 font-mono text-[13px] leading-relaxed break-words whitespace-pre-wrap ${running ? 'opacity-40' : ''}`}>
                  {parsed ?? result.output}
                </pre>
              )}
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer text-soft hover:text-ink">{t('showPrompt')}</summary>
                <pre className="selectable mt-2 max-h-80 overflow-y-auto rounded-lg p-4 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap" style={{ background: 'var(--code)' }}>
                  {prompts?.[task][version]}
                </pre>
              </details>
            </section>
          )
        })}
      </div>
    </PageFrame>
  )
}
