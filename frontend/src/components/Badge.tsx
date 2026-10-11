import type { ReactNode } from 'react'

export type Tone = 'neutral' | 'accent' | 'pass' | 'warn' | 'fail' | 'info' | 'muted'

const TONE: Record<Tone, string> = {
  neutral: 'bg-slate-100 text-slate-800 ring-slate-300',
  muted: 'bg-white text-slate-600 ring-slate-200',
  accent: 'bg-accent-50 text-accent-800 ring-accent-200',
  pass: 'bg-pass-50 text-pass-800 ring-pass-200',
  warn: 'bg-warn-50 text-warn-800 ring-warn-200',
  fail: 'bg-fail-50 text-fail-800 ring-fail-200',
  info: 'bg-info-50 text-info-800 ring-info-200',
}

export function toneText(tone: Tone): string {
  return {
    neutral: 'text-slate-700',
    muted: 'text-slate-500',
    accent: 'text-accent-700',
    pass: 'text-pass-700',
    warn: 'text-warn-700',
    fail: 'text-fail-700',
    info: 'text-info-700',
  }[tone]
}

export interface BadgeProps {
  tone?: Tone
  icon?: ReactNode
  children: ReactNode
  className?: string
  title?: string
}

/** Small status label. Colour is always paired with text (and usually an icon). */
export function Badge({ tone = 'neutral', icon, children, className = '', title }: BadgeProps) {
  return (
    <span
      title={title}
      className={`inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset ${TONE[tone]} ${className}`}
    >
      {icon ? <span className="inline-flex shrink-0 [&>svg]:size-3.5" aria-hidden="true">{icon}</span> : null}
      <span className="truncate">{children}</span>
    </span>
  )
}
