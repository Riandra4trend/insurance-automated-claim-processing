import { formatConfidence, isNum } from '../lib/format'

/** Horizontal bar for a 0..1 confidence; the percentage is always printed next to it. */
export function ConfidenceBar({ value, label, className = '' }: { value: number | null | undefined; label?: string; className?: string }) {
  if (!isNum(value)) return <span className="text-sm text-slate-400">—</span>
  const pct = Math.max(0, Math.min(1, value)) * 100
  const color = value >= 0.85 ? 'bg-pass-600' : value >= 0.6 ? 'bg-warn-500' : 'bg-fail-600'
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <span
        className="relative h-1.5 w-16 overflow-hidden rounded-full bg-slate-200"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(pct)}
        aria-label={label}
      >
        <span className={`absolute inset-y-0 left-0 rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </span>
      <span className="text-xs text-slate-700 tabular">{formatConfidence(value)}</span>
    </span>
  )
}
