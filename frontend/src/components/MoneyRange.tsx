import { useI18n } from '../i18n'
import { formatIDR, formatRange, isNum } from '../lib/format'

/** Compact IDR range ("Rp18,5 jt–Rp22 jt"); the exact values are available as a tooltip. */
export function MoneyRange({ low, high, className = '' }: { low: number | null | undefined; high: number | null | undefined; className?: string }) {
  const { lang } = useI18n()
  if (!isNum(low) && !isNum(high)) return <span className={`text-slate-400 ${className}`}>—</span>
  const exact = isNum(low) && isNum(high) && low !== high ? `${formatIDR(low, lang)} – ${formatIDR(high, lang)}` : formatIDR(isNum(low) ? low : high, lang)
  return (
    <span className={`tabular whitespace-nowrap ${className}`} title={exact}>
      {formatRange(low, high, lang)}
    </span>
  )
}

export function Money({ value, className = '' }: { value: number | null | undefined; className?: string }) {
  const { lang } = useI18n()
  return <span className={`tabular whitespace-nowrap ${className}`}>{formatIDR(value, lang)}</span>
}
