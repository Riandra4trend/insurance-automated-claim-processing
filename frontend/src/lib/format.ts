import type { Lang } from '../i18n'

/** Formatting helpers: IDR money, ranges, dates, durations and percentages, localised for id / en. */

const NUMBER_LOCALE: Record<Lang, string> = { id: 'id-ID', en: 'en-US' }
const DATE_LOCALE: Record<Lang, string> = { id: 'id-ID', en: 'en-GB' }

export function isNum(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

export function formatNumber(value: number | null | undefined, lang: Lang, maxFractionDigits = 0): string {
  if (!isNum(value)) return '—'
  return new Intl.NumberFormat(NUMBER_LOCALE[lang], { maximumFractionDigits: maxFractionDigits }).format(value)
}

/** Rp18.500.000 (id) / Rp18,500,000 (en). */
export function formatIDR(amount: number | null | undefined, lang: Lang): string {
  if (!isNum(amount)) return '—'
  const sign = amount < 0 ? '-' : ''
  const grouped = new Intl.NumberFormat(NUMBER_LOCALE[lang], { maximumFractionDigits: 0 }).format(Math.abs(Math.round(amount)))
  return `${sign}Rp${grouped}`
}

/** Rp18,5 jt (id) / Rp18.5M (en) — compact form for ranges and cards. */
export function formatIDRShort(amount: number | null | undefined, lang: Lang): string {
  if (!isNum(amount)) return '—'
  const abs = Math.abs(amount)
  let value: number
  let unit: string
  if (abs >= 1e9) {
    value = amount / 1e9
    unit = lang === 'id' ? 'M' : 'B'
  } else if (abs >= 1e6) {
    value = amount / 1e6
    unit = lang === 'id' ? 'jt' : 'M'
  } else if (abs >= 1e3) {
    value = amount / 1e3
    unit = lang === 'id' ? 'rb' : 'K'
  } else {
    return formatIDR(amount, lang)
  }
  let text = value.toFixed(1).replace(/\.0$/, '')
  if (lang === 'id') text = text.replace('.', ',')
  return `Rp${text}${lang === 'id' ? ' ' : ''}${unit}`
}

/** Rp18,5 jt–Rp22 jt (id) / Rp18.5M–Rp22M (en). A single value when low equals high. */
export function formatRange(low: number | null | undefined, high: number | null | undefined, lang: Lang): string {
  if (!isNum(low) && !isNum(high)) return '—'
  if (!isNum(low)) return formatIDRShort(high, lang)
  if (!isNum(high) || low === high) return formatIDRShort(low, lang)
  return `${formatIDRShort(low, lang)}–${formatIDRShort(high, lang)}`
}

const DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/

/** Parses API dates. Date-only values ("2026-10-03") are local calendar dates, not UTC midnight. */
export function parseDate(value: string | null | undefined): Date | null {
  if (!value) return null
  const m = DATE_ONLY.exec(value)
  const d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(value)
  return Number.isNaN(d.getTime()) ? null : d
}

export function formatDate(value: string | null | undefined, lang: Lang): string {
  const d = parseDate(value)
  if (!d) return '—'
  return new Intl.DateTimeFormat(DATE_LOCALE[lang], { day: 'numeric', month: 'short', year: 'numeric' }).format(d)
}

export function formatDateTime(value: string | null | undefined, lang: Lang): string {
  const d = parseDate(value)
  if (!d) return '—'
  return new Intl.DateTimeFormat(DATE_LOCALE[lang], {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(d)
}

export function formatTime(value: string | null | undefined, lang: Lang): string {
  const d = parseDate(value)
  if (!d) return '—'
  return new Intl.DateTimeFormat(DATE_LOCALE[lang], { hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(d)
}

/** Compact duration: "3j 20m" / "3h 20m"; "2h 5j" / "2d 5h" above 48 hours; "45m" under an hour. */
export function formatDuration(ms: number, lang: Lang): string {
  const totalMinutes = Math.max(0, Math.floor(Math.abs(ms) / 60000))
  const days = Math.floor(totalMinutes / 1440)
  const hours = Math.floor((totalMinutes % 1440) / 60)
  const minutes = totalMinutes % 60
  const u = lang === 'id' ? { d: 'h', h: 'j', m: 'm' } : { d: 'd', h: 'h', m: 'm' }
  if (totalMinutes >= 48 * 60) return `${days}${u.d} ${hours}${u.h}`
  const allHours = Math.floor(totalMinutes / 60)
  if (allHours > 0) return `${allHours}${u.h} ${minutes}${u.m}`
  return `${minutes}${u.m}`
}

export function formatMs(ms: number | null | undefined, lang: Lang): string {
  if (!isNum(ms)) return '—'
  if (ms < 1000) return `${formatNumber(ms, lang)} ms`
  return `${formatNumber(ms / 1000, lang, 1)} s`
}

/** 0.813 -> "81%". */
export function formatConfidence(value: number | null | undefined): string {
  if (!isNum(value)) return '—'
  return `${Math.round(value * 100)}%`
}

/** Already-a-percentage values from the dashboard: 98.5 -> "98,5%" / "98.5%". */
export function formatPct(value: number | null | undefined, lang: Lang): string {
  if (!isNum(value)) return '—'
  return `${formatNumber(value, lang, 1)}%`
}

export function formatBytes(bytes: number | null | undefined, lang: Lang): string {
  if (!isNum(bytes)) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${formatNumber(bytes / 1024, lang, 0)} KB`
  return `${formatNumber(bytes / (1024 * 1024), lang, 1)} MB`
}

/** Today's date as YYYY-MM-DD in the browser's local time zone (for <input type="date" max>). */
export function todayIso(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

/** Parses user-typed rupiah amounts ("18.500.000", "Rp 18,500,000", "18500000"). */
export function parseAmountInput(text: string): number | null {
  const digits = text.replace(/[^0-9]/g, '')
  if (!digits) return null
  const n = Number(digits)
  return Number.isFinite(n) ? n : null
}

export function initials(name: string | null | undefined): string {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? '') : '')).toUpperCase() || '?'
}
