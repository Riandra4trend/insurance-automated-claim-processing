import { ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react'
import { useI18n } from '../i18n'
import { formatNumber, isNum } from '../lib/format'

/** Fraud score 0..100 with level text and icon (routing thresholds: 30 review, 60 referral). */
export function FraudScore({ score, compact = false }: { score: number | null | undefined; compact?: boolean }) {
  const { t, lang } = useI18n()
  if (!isNum(score)) return <span className="text-sm text-slate-400">—</span>
  const level = score >= 60 ? 'high' : score >= 30 ? 'medium' : 'low'
  const style = {
    high: { cls: 'text-fail-700', bar: 'bg-fail-600', Icon: ShieldAlert },
    medium: { cls: 'text-warn-700', bar: 'bg-warn-500', Icon: ShieldQuestion },
    low: { cls: 'text-pass-700', bar: 'bg-pass-600', Icon: ShieldCheck },
  }[level]
  const levelText = t(`fraud.level.${level}`)
  const label = t('fraud.scoreLabel', { score: formatNumber(score, lang, 1), level: levelText })
  return (
    <span className={`inline-flex items-center gap-1.5 ${style.cls}`} title={label}>
      <style.Icon className="size-4 shrink-0" aria-hidden="true" />
      <span className="text-sm font-semibold tabular">{formatNumber(score, lang, 0)}</span>
      {compact ? <span className="sr-only">{levelText}</span> : <span className="text-xs">{levelText}</span>}
      {!compact ? (
        <span className="h-1.5 w-12 overflow-hidden rounded-full bg-slate-200" aria-hidden="true">
          <span className={`block h-full ${style.bar}`} style={{ width: `${Math.min(100, Math.max(0, score))}%` }} />
        </span>
      ) : null}
    </span>
  )
}
