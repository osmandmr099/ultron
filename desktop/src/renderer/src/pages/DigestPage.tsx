import { RefreshCw } from 'lucide-react'
import { Button, PageFrame, Problem } from '../components/ui'
import { useText } from '../i18n'
import type { Digest } from '../types'

interface Props {
  digest: Digest | null
  loading: boolean
  problem: string
  onCreate: (refresh: boolean) => void
}

export function DigestPage({ digest, loading, problem, onCreate }: Props) {
  const t = useText()
  const action = digest && (
    <Button disabled={loading} onClick={() => onCreate(true)}>
      <RefreshCw size={14} className={loading ? 'pulse' : ''} />
      {t('refresh')}
    </Button>
  )
  return (
    <PageFrame title={t('digest')} intro={t('digestIntro')} action={action}>
      {loading && <p className="pulse mb-6 text-soft">{t('creatingDigest')}</p>}
      {problem && <Problem>{problem}</Problem>}
      {!digest && !loading && (
        <div className="space-y-4">
          <p>{t('noDigest')}</p>
          <Button primary onClick={() => onCreate(false)}>{t('createDigest')}</Button>
        </div>
      )}
      {digest && (
        <div className="selectable">
          <p className="mb-8 text-lg leading-relaxed">{digest.overview}</p>
          <ol className="divide-y divide-line border-y border-line">
            {digest.items.map((item) => (
              <li key={item.url} className="py-5">
                <p className="mb-1 text-[13px] text-soft">
                  <span className="font-medium text-ink">{item.category}</span> {item.source}
                </p>
                <a href={item.url} target="_blank" rel="noreferrer" className="text-[17px] leading-snug font-semibold hover:text-cloud">{item.title}</a>
                <p className="mt-1.5">{item.summary}</p>
                <p className="mt-1 text-soft">{item.why}</p>
              </li>
            ))}
          </ol>
          <p className="mt-4 text-[13px] text-soft">{t('writtenBy')} {digest.model}, {digest.day}</p>
        </div>
      )}
    </PageFrame>
  )
}
