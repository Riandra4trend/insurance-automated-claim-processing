import { CheckCircle2, CircleSlash } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useDashboard, useMeta } from '../../api/hooks'
import type { DashboardMetrics } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Card, CardBody, CardHeader } from '../../components/Card'
import { ErrorState, SkeletonCard } from '../../components/Feedback'
import { PageContainer, PageHeader } from '../../components/Layout'
import { StatusBadge } from '../../components/StatusBadge'
import { Table, Td, Th, THead } from '../../components/Table'
import { useI18n, type Lang } from '../../i18n'
import { formatDate, formatDateTime, formatNumber, formatPct, isNum } from '../../lib/format'

const PERIODS = [7, 30, 90] as const

/** Operational dashboard (CL-FR-92) with the PRD goal metrics; null metrics render as "—". */
export function DashboardPage() {
  const { t, lang } = useI18n()
  const [days, setDays] = useState<number>(30)
  const dashboard = useDashboard(days)
  const data = dashboard.data

  return (
    <PageContainer>
      <PageHeader title={t('dash.title')} subtitle={data ? t('dash.generated', { date: formatDateTime(data.generated_at, lang) }) : undefined} />
      <div role="group" aria-label={t('dash.period')} className="mb-5 inline-flex overflow-hidden rounded-md border border-slate-300 bg-white">
        {PERIODS.map((p) => (
          <button
            key={p}
            type="button"
            aria-pressed={days === p}
            onClick={() => setDays(p)}
            className={`px-3 py-1.5 text-sm font-medium ${days === p ? 'bg-slate-800 text-white' : 'text-slate-700 hover:bg-slate-100'}`}
          >
            {t('dash.days', { n: p })}
          </button>
        ))}
      </div>

      {dashboard.isLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 8 }, (_, i) => (
            <SkeletonCard key={i} rows={1} />
          ))}
        </div>
      ) : dashboard.error || !data ? (
        <ErrorState error={dashboard.error} onRetry={() => dashboard.refetch()} />
      ) : (
        <div className={`space-y-6 transition-opacity ${dashboard.isFetching && dashboard.isPlaceholderData ? 'opacity-60' : ''}`}>
          <Kpis data={data} lang={lang} />
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <Card labelledBy="per-day-heading">
              <CardHeader id="per-day-heading" title={t('dash.perDay')} />
              <CardBody>
                <ClaimsPerDayChart byDay={data.volume.by_day} days={data.period_days} />
              </CardBody>
            </Card>
            <Card labelledBy="mix-heading">
              <CardHeader id="mix-heading" title={t('dash.mix')} />
              <CardBody>
                <RecommendationMix mix={data.triage.recommendation_mix} />
              </CardBody>
            </Card>
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card labelledBy="overrides-heading">
              <CardHeader id="overrides-heading" title={t('dash.overrides')} />
              <CardBody>
                <OverridesTable data={data} />
              </CardBody>
            </Card>
            <Card labelledBy="status-heading">
              <CardHeader id="status-heading" title={t('dash.byStatus')} />
              <CardBody>
                <ByStatus byStatus={data.volume.by_status} />
              </CardBody>
            </Card>
          </div>
        </div>
      )}
    </PageContainer>
  )
}

function Tile({ label, value, sub, tone, badge }: { label: string; value: ReactNode; sub?: ReactNode; tone?: 'fail' | 'warn' | 'pass'; badge?: ReactNode }) {
  const toneCls = tone === 'fail' ? 'border-l-fail-600' : tone === 'warn' ? 'border-l-warn-500' : tone === 'pass' ? 'border-l-pass-600' : 'border-l-transparent'
  return (
    <div className={`card border-l-4 p-4 ${toneCls}`}>
      <p className="text-sm text-slate-600">{label}</p>
      <div className="mt-1 flex flex-wrap items-baseline gap-2">
        <p className="text-2xl font-semibold text-slate-900">{value}</p>
        {badge}
      </div>
      {sub ? <p className="mt-1 text-xs text-slate-500">{sub}</p> : null}
    </div>
  )
}

function Kpis({ data, lang }: { data: DashboardMetrics; lang: Lang }) {
  const { t } = useI18n()
  const minutes = (v: number | null) => (isNum(v) ? t('unit.min', { v: formatNumber(v, lang, 1) }) : '—')
  const hours = (v: number | null) => (isNum(v) ? t('unit.hours', { v: formatNumber(v, lang, 1) }) : '—')
  const seconds = (v: number | null) => (isNum(v) ? t('unit.sec', { v: formatNumber(v, lang, 1) }) : '—')
  const stp = data.stp_readiness
  return (
    <section aria-label={t('dash.title')} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Tile label={t('kpi.submitted')} value={formatNumber(data.volume.submitted, lang)} sub={t('kpi.submittedSub', { n: formatNumber(data.volume.created, lang) })} />
      <Tile label={t('kpi.triagedAuto')} value={formatPct(data.triage.triaged_automatically_pct, lang)} />
      <Tile label={t('kpi.latency')} value={minutes(data.triage.latency_minutes_p95)} sub={t('kpi.latencySub', { p50: minutes(data.triage.latency_minutes_p50), pipe: seconds(data.triage.pipeline_seconds_p95) })} />
      <Tile label={t('kpi.cycle')} value={`${hours(data.cycle_time_hours.p50)} / ${hours(data.cycle_time_hours.p90)}`} />
      <Tile label={t('kpi.handling')} value={minutes(data.officer_handling_minutes.p50)} sub={t('kpi.handlingSub', { p90: minutes(data.officer_handling_minutes.p90) })} />
      <Tile label={t('kpi.override')} value={formatPct(data.overrides.override_rate_pct, lang)} sub={t('kpi.overrideSub', { n: formatNumber(data.overrides.decisions, lang) })} />
      <Tile label={t('kpi.extraction')} value={formatPct(data.extraction.accuracy_pct, lang)} sub={t('kpi.extractionSub', { c: data.extraction.corrections, n: data.extraction.reviewed_key_fields })} />
      <Tile label={t('kpi.fraudHit')} value={formatPct(data.fraud.hit_rate_pct, lang)} sub={t('kpi.fraudHitSub', { confirmed: data.fraud.confirmed, closed: data.fraud.closed, referrals: data.fraud.referrals })} />
      <Tile label={t('kpi.damage')} value={formatPct(data.damage_estimate.accuracy_pct, lang)} sub={t('kpi.damageSub', { hits: data.damage_estimate.within_20pct, n: data.damage_estimate.approved_with_estimate })} />
      <Tile label={t('kpi.completeness')} value={formatPct(data.completeness.complete_at_submission_pct, lang)} />
      <Tile
        label={t('kpi.stp')}
        value={formatPct(stp.agreement_pct, lang)}
        tone={stp.ready ? 'pass' : undefined}
        badge={
          stp.ready ? (
            <Badge tone="pass" icon={<CheckCircle2 />}>
              {t('kpi.stpReady')}
            </Badge>
          ) : (
            <Badge tone="muted" icon={<CircleSlash />}>
              {t('kpi.stpNotReady')}
            </Badge>
          )
        }
        sub={t('kpi.stpSub', { gate: formatNumber(stp.gate_pct, lang), n: stp.fast_track_decisions_90d })}
      />
      <Tile label={t('kpi.sla')} value={formatNumber(data.sla.breached_open, lang)} tone={data.sla.breached_open > 0 ? 'fail' : undefined} />
      <Tile label={t('kpi.gaps')} value={formatNumber(data.price_list_gaps_open, lang)} tone={data.price_list_gaps_open > 0 ? 'warn' : undefined} />
    </section>
  )
}

function isoDay(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

/** Clean axis maximum: 1, 2, 5 × 10^n. */
function niceMax(value: number): number {
  if (value <= 4) return Math.max(1, Math.ceil(value))
  const exp = 10 ** Math.floor(Math.log10(value))
  for (const m of [1, 2, 5, 10]) if (m * exp >= value) return m * exp
  return 10 * exp
}

/** Single-series column chart (one hue, hairline grid, 4px rounded data-ends) with hover readout and a table view. */
function ClaimsPerDayChart({ byDay, days }: { byDay: Record<string, number>; days: number }) {
  const { t, lang } = useI18n()
  const [hover, setHover] = useState<number | null>(null)
  const series = Array.from({ length: days }, (_, i) => {
    const d = new Date()
    d.setDate(d.getDate() - (days - 1 - i))
    const key = isoDay(d)
    return { key, value: byDay[key] ?? 0 }
  })
  // Submissions outside the window (time-zone edges) are still counted in the total.
  const total = Object.values(byDay).reduce((a, b) => a + b, 0)
  const max = Math.max(0, ...series.map((s) => s.value))
  if (total === 0) return <p className="text-sm text-slate-600">{t('dash.noData')}</p>
  const peak = series.reduce((best, s) => (s.value > best.value ? s : best), series[0])
  const yMax = niceMax(max)
  const W = 640
  const H = 220
  const pad = { top: 12, right: 8, bottom: 26, left: 32 }
  const plotW = W - pad.left - pad.right
  const plotH = H - pad.top - pad.bottom
  const slot = plotW / series.length
  const barW = Math.min(24, Math.max(2, slot - 2))
  const ticks = yMax <= 4 ? Array.from({ length: yMax + 1 }, (_, i) => i) : Number.isInteger(yMax / 2) ? [0, yMax / 2, yMax] : [0, yMax]
  const labelEvery = Math.ceil(series.length / 8)
  const y = (v: number) => pad.top + plotH - (v / yMax) * plotH
  const hovered = hover !== null ? series[hover] : null

  return (
    <figure className="space-y-2">
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label={t('dash.chartSummary', { total, days, max: peak.value, date: formatDate(peak.key, lang) })} onPointerLeave={() => setHover(null)}>
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={pad.left} x2={W - pad.right} y1={y(tick)} y2={y(tick)} stroke="#e2e8f0" strokeWidth={1} />
              <text x={pad.left - 6} y={y(tick)} dy="0.32em" textAnchor="end" className="fill-slate-500" style={{ fontSize: 11 }}>
                {formatNumber(tick, lang)}
              </text>
            </g>
          ))}
          {series.map((s, i) => {
            const x = pad.left + i * slot + (slot - barW) / 2
            const top = y(s.value)
            const h = pad.top + plotH - top
            const r = Math.min(4, barW / 2, h)
            return (
              <g key={s.key} onPointerEnter={() => setHover(i)}>
                <rect x={pad.left + i * slot} y={pad.top} width={slot} height={plotH} fill="transparent" />
                {s.value > 0 ? (
                  <path
                    d={`M${x},${pad.top + plotH} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} Q${x + barW},${top} ${x + barW},${top + r} V${pad.top + plotH} Z`}
                    fill={hover === i ? 'var(--color-accent-700)' : 'var(--color-accent-500)'}
                  />
                ) : null}
                {(series.length - 1 - i) % labelEvery === 0 ? (
                  <text x={pad.left + i * slot + slot / 2} y={H - 8} textAnchor="middle" className="fill-slate-500" style={{ fontSize: 10.5 }}>
                    {new Intl.DateTimeFormat(lang === 'id' ? 'id-ID' : 'en-GB', { day: 'numeric', month: 'short' }).format(new Date(`${s.key}T00:00:00`))}
                  </text>
                ) : null}
              </g>
            )
          })}
          <line x1={pad.left} x2={W - pad.right} y1={pad.top + plotH} y2={pad.top + plotH} stroke="#94a3b8" strokeWidth={1} />
        </svg>
        {hovered ? (
          <div className="pointer-events-none absolute top-0 right-0 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs shadow-(--shadow-card)" aria-hidden="true">
            <span className="font-semibold text-slate-900">{formatNumber(hovered.value, lang)}</span> <span className="text-slate-500">· {formatDate(hovered.key, lang)}</span>
          </div>
        ) : null}
      </div>
      <figcaption className="text-xs text-slate-500">{t('dash.chartSummary', { total, days, max: peak.value, date: formatDate(peak.key, lang) })}</figcaption>
      <details className="text-sm">
        <summary className="cursor-pointer text-xs font-medium text-slate-600">{t('dash.tableView')}</summary>
        <div className="relative mt-2 max-h-60 overflow-y-auto">
          <Table caption={t('dash.perDay')}>
            <THead>
              <tr>
                <Th>{t('common.date')}</Th>
                <Th align="right">{t('kpi.submitted')}</Th>
              </tr>
            </THead>
            <tbody>
              {series
                .filter((s) => s.value > 0)
                .map((s) => (
                  <tr key={s.key}>
                    <Td>{formatDate(s.key, lang)}</Td>
                    <Td align="right">{formatNumber(s.value, lang)}</Td>
                  </tr>
                ))}
            </tbody>
          </Table>
        </div>
      </details>
    </figure>
  )
}

/** Recommendation mix as a labelled bar list (one hue; the labels carry identity). */
function RecommendationMix({ mix }: { mix: Record<string, number> }) {
  const { t, lang } = useI18n()
  const meta = useMeta()
  const entries = Object.entries(mix).sort((a, b) => b[1] - a[1])
  const total = entries.reduce((sum, [, n]) => sum + n, 0)
  if (!total) return <p className="text-sm text-slate-600">{t('dash.noData')}</p>
  const max = Math.max(...entries.map(([, n]) => n))
  return (
    <ul className="space-y-3">
      {entries.map(([status, count]) => (
        <li key={status}>
          <div className="mb-1 flex items-center justify-between gap-2 text-sm">
            <StatusBadge kind="recommendation" value={status} label={meta.data?.recommendations[status]} />
            <span className="text-slate-700">
              <span className="font-semibold text-slate-900">{formatNumber(count, lang)}</span> · {formatPct((100 * count) / total, lang)}
            </span>
          </div>
          <div className="h-2 rounded-full bg-slate-100" aria-hidden="true">
            <div className="h-2 rounded-full bg-accent-500" style={{ width: `${(count / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  )
}

function OverridesTable({ data }: { data: DashboardMetrics }) {
  const { t, lang } = useI18n()
  const meta = useMeta()
  const rows = Object.entries(data.overrides.by_recommendation)
  if (!rows.length) return <p className="text-sm text-slate-600">{t('dash.noData')}</p>
  return (
    <Table caption={t('dash.overrides')}>
      <THead>
        <tr>
          <Th>{t('col.recommendation')}</Th>
          <Th align="right">{t('dash.col.decisions')}</Th>
          <Th align="right">{t('dash.col.overrides')}</Th>
          <Th align="right">{t('dash.col.rate')}</Th>
        </tr>
      </THead>
      <tbody>
        {rows.map(([status, row]) => (
          <tr key={status}>
            <Td>
              <StatusBadge kind="recommendation" value={status} label={meta.data?.recommendations[status]} />
            </Td>
            <Td align="right">{formatNumber(row.decisions, lang)}</Td>
            <Td align="right">{formatNumber(row.overrides, lang)}</Td>
            <Td align="right">{row.decisions ? formatPct((100 * row.overrides) / row.decisions, lang) : '—'}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  )
}

function ByStatus({ byStatus }: { byStatus: Record<string, number> }) {
  const { t, lang } = useI18n()
  const meta = useMeta()
  const entries = Object.entries(byStatus).sort((a, b) => b[1] - a[1])
  if (!entries.length) return <p className="text-sm text-slate-600">{t('dash.noData')}</p>
  return (
    <ul className="divide-y divide-slate-100">
      {entries.map(([status, count]) => (
        <li key={status} className="flex items-center justify-between py-1.5 text-sm">
          <StatusBadge kind="claim" value={status} label={meta.data?.claim_statuses[status]} />
          <span className="font-semibold text-slate-900">{formatNumber(count, lang)}</span>
        </li>
      ))}
    </ul>
  )
}
