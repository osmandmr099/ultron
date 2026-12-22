import type { ButtonHTMLAttributes, ReactNode } from 'react'

export function Button({ primary, className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { primary?: boolean }) {
  const look = primary ? 'bg-ink text-canvas hover:opacity-85' : 'border border-line hover:bg-hover'
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-lg px-3.5 text-sm font-medium transition disabled:opacity-40 ${look} ${className}`}
    />
  )
}

export function IconButton({ label, className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      {...props}
      className={`grid size-8 shrink-0 place-items-center rounded-lg text-soft transition hover:bg-hover hover:text-ink disabled:opacity-40 ${className}`}
    />
  )
}

export function PageFrame({ title, intro, action, children }: { title: string; intro?: string; action?: ReactNode; children: ReactNode }) {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl px-8 pt-6 pb-16">
        <header className="mb-8 flex items-start justify-between gap-6">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
            {intro && <p className="mt-1 text-soft">{intro}</p>}
          </div>
          {action}
        </header>
        {children}
      </div>
    </div>
  )
}

export function Problem({ children }: { children: ReactNode }) {
  return <p role="alert" className="selectable my-3 text-sm text-danger">{children}</p>
}
