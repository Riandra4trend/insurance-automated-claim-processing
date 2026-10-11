import { useRef, type KeyboardEvent, type ReactNode } from 'react'

export interface TabItem<T extends string = string> {
  id: T
  label: ReactNode
  /** Small counter / status next to the label. */
  badge?: ReactNode
}

export interface TabsProps<T extends string> {
  items: TabItem<T>[]
  value: T
  onChange: (id: T) => void
  /** Unique prefix for tab / panel ids. */
  idPrefix: string
  label: string
  className?: string
  size?: 'sm' | 'md'
  /** Wrap onto several lines instead of scrolling horizontally (narrow panels). */
  wrap?: boolean
}

export function tabId(prefix: string, id: string) {
  return `${prefix}-tab-${id}`
}

export function panelId(prefix: string, id: string) {
  return `${prefix}-panel-${id}`
}

/** WAI-ARIA tabs with automatic activation: arrow keys, Home and End move between tabs. */
export function Tabs<T extends string>({ items, value, onChange, idPrefix, label, className = '', size = 'md', wrap = false }: TabsProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next = -1
    if (event.key === 'ArrowRight') next = (index + 1) % items.length
    else if (event.key === 'ArrowLeft') next = (index - 1 + items.length) % items.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = items.length - 1
    if (next < 0) return
    event.preventDefault()
    onChange(items[next].id)
    refs.current[next]?.focus()
  }

  return (
    <div role="tablist" aria-label={label} className={`relative flex border-b border-slate-200 ${wrap ? 'flex-wrap gap-x-0.5' : 'gap-x-1 overflow-x-auto'} ${className}`}>
      {items.map((item, index) => {
        const selected = item.id === value
        return (
          <button
            key={item.id}
            ref={(el) => {
              refs.current[index] = el
            }}
            type="button"
            role="tab"
            id={tabId(idPrefix, item.id)}
            aria-selected={selected}
            aria-controls={panelId(idPrefix, item.id)}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(item.id)}
            onKeyDown={(e) => onKeyDown(e, index)}
            className={`-mb-px inline-flex shrink-0 items-center gap-1.5 border-b-2 font-medium whitespace-nowrap transition-colors ${
              size === 'sm' ? 'px-2 py-2 text-xs' : 'px-3 py-2.5 text-sm'
            } ${selected ? 'border-accent-700 text-accent-800' : 'border-transparent text-slate-600 hover:border-slate-300 hover:text-slate-900'}`}
          >
            {item.label}
            {item.badge}
          </button>
        )
      })}
    </div>
  )
}

export function TabPanel({ idPrefix, id, active, children, className = '' }: { idPrefix: string; id: string; active: boolean; children: ReactNode; className?: string }) {
  if (!active) return null
  return (
    <div role="tabpanel" id={panelId(idPrefix, id)} aria-labelledby={tabId(idPrefix, id)} tabIndex={0} className={className}>
      {children}
    </div>
  )
}
