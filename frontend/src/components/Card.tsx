import type { ReactNode } from 'react'

export function Card({ children, className = '', as: Tag = 'section', labelledBy }: { children: ReactNode; className?: string; as?: 'section' | 'div' | 'article'; labelledBy?: string }) {
  return (
    <Tag className={`card ${className}`} aria-labelledby={labelledBy}>
      {children}
    </Tag>
  )
}

export function CardHeader({ title, subtitle, actions, id, level = 2 }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; id?: string; level?: 2 | 3 }) {
  const Heading = level === 2 ? 'h2' : 'h3'
  return (
    <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-200 px-4 py-3">
      <div className="min-w-0">
        <Heading id={id} className="text-sm font-semibold text-slate-900">
          {title}
        </Heading>
        {subtitle ? <div className="mt-0.5 text-xs text-slate-500">{subtitle}</div> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  )
}

export function CardBody({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`p-4 ${className}`}>{children}</div>
}

/** A plain titled block inside a panel (no card chrome). */
export function Section({ title, children, actions, className = '' }: { title: ReactNode; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section className={className}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        {actions}
      </div>
      {children}
    </section>
  )
}

export interface KeyValueItem {
  label: ReactNode
  value: ReactNode
  hidden?: boolean
}

/** Definition list in a responsive grid. */
export function KeyValue({ items, columns = 2 }: { items: KeyValueItem[]; columns?: 1 | 2 | 3 }) {
  const grid = columns === 1 ? 'grid-cols-1' : columns === 2 ? 'grid-cols-1 sm:grid-cols-2' : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3'
  return (
    <dl className={`grid gap-x-6 gap-y-3 ${grid}`}>
      {items
        .filter((item) => !item.hidden)
        .map((item, index) => (
          <div key={index} className="min-w-0">
            <dt className="text-xs font-medium text-slate-500">{item.label}</dt>
            <dd className="mt-0.5 text-sm break-words text-slate-900">{item.value ?? '—'}</dd>
          </div>
        ))}
    </dl>
  )
}
