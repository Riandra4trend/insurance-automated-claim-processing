import { AlarmClockOff, Clock, PauseCircle } from 'lucide-react'
import { useI18n } from '../i18n'
import { formatDateTime, formatDuration, parseDate } from '../lib/format'
import { useNow } from '../lib/hooks'

const FINAL_STATUSES = new Set(['APPROVED', 'DECLINED', 'WITHDRAWN', 'CLOSED'])

export interface SlaChipProps {
  dueAt: string | null | undefined
  paused?: boolean
  breached?: boolean
  /** Claim status: decided / closed claims have no running SLA. */
  status?: string | null
}

/** Time left on the SLA: "3j 20m" / "3h 20m"; red when breached, grey when paused (waiting for the customer). */
export function SlaChip({ dueAt, paused, breached, status }: SlaChipProps) {
  const { t, lang } = useI18n()
  const now = useNow(30_000)
  const due = parseDate(dueAt)
  if (!due || (status && FINAL_STATUSES.has(status))) return <span className="text-xs text-slate-400">{t('sla.none')}</span>
  const remaining = due.getTime() - now
  const title = formatDateTime(dueAt, lang)
  let cls = 'bg-slate-100 text-slate-800 ring-slate-300'
  let icon = <Clock className="size-3.5" aria-hidden="true" />
  let text: string
  if (paused) {
    cls = 'bg-slate-100 text-slate-500 ring-slate-200'
    icon = <PauseCircle className="size-3.5" aria-hidden="true" />
    text = t('sla.paused')
  } else if (breached || remaining < 0) {
    cls = 'bg-fail-50 text-fail-800 ring-fail-200'
    icon = <AlarmClockOff className="size-3.5" aria-hidden="true" />
    text = t('sla.overdue', { d: formatDuration(remaining, lang) })
  } else {
    if (remaining < 4 * 3600_000) cls = 'bg-warn-50 text-warn-800 ring-warn-200'
    text = formatDuration(remaining, lang)
  }
  return (
    <span title={title} aria-label={t('sla.label', { text })} className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset tabular ${cls}`}>
      {icon}
      {text}
    </span>
  )
}
