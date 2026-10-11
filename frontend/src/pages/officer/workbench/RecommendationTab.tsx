import { ArrowRightCircle, Eye, MinusCircle, PlusCircle } from 'lucide-react'
import type { Decision, PayableBreakdown, VisibleRecommendation } from '../../../api/types'
import { Badge } from '../../../components/Badge'
import { ConfidenceBar } from '../../../components/ConfidenceBar'
import { Callout } from '../../../components/Feedback'
import { FraudScore } from '../../../components/FraudScore'
import { Money, MoneyRange } from '../../../components/MoneyRange'
import { StatusBadge } from '../../../components/StatusBadge'
import { Table, Td, Th, THead } from '../../../components/Table'
import { useI18n } from '../../../i18n'
import { formatDateTime } from '../../../lib/format'
import { useWorkbench } from './context'
import { EvidenceButton } from './EvidenceButton'

/** Recommendation (CL-FR-70/71): status, confidence, ranges, top-3 reasons with evidence, next step, narrative, payable. */
export function RecommendationTab() {
  const { claim } = useWorkbench()
  const { t, L } = useI18n()
  const rec = claim.recommendation

  return (
    <div className="space-y-5">
      {!rec ? (
        <Callout tone="info">{t('rec.none')}</Callout>
      ) : rec.hidden ? (
        <Callout tone="info" title={L(rec.reason)}>
          <p className="flex items-center gap-1.5">
            <Eye className="size-4" aria-hidden="true" />
            {t('rec.hiddenHint')}
          </p>
        </Callout>
      ) : (
        <VisibleRecommendationView rec={rec} />
      )}
      {claim.decisions.length ? <DecisionHistory decisions={claim.decisions} /> : null}
    </div>
  )
}

function VisibleRecommendationView({ rec }: { rec: VisibleRecommendation }) {
  const { t, L, c, lang } = useI18n()
  const routing = rec.routing as { queue?: string; sla_hours?: number } | null
  return (
    <>
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge kind="recommendation" value={rec.status} label={rec.title} className="px-3 py-1 text-sm" />
            {routing?.queue ? <span className="text-xs text-slate-500">{t('rec.routing', { queue: c('queue', routing.queue), hours: routing.sla_hours ?? '—' })}</span> : null}
          </div>
          <div className="flex items-center gap-2 text-sm text-slate-700">
            <span>{t('rec.confidence')}</span>
            <ConfidenceBar value={rec.confidence} label={t('rec.confidence')} />
          </div>
        </div>
        <dl className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-md bg-slate-50 p-3">
            <dt className="text-xs text-slate-500">{t('rec.damageRange')}</dt>
            <dd className="mt-0.5 text-lg font-semibold text-slate-900">
              <MoneyRange low={rec.damage_low} high={rec.damage_high} />
            </dd>
          </div>
          <div className="rounded-md bg-accent-50 p-3">
            <dt className="text-xs text-accent-800">{t('rec.netPayable')}</dt>
            <dd className="mt-0.5 text-lg font-semibold text-accent-900">
              <MoneyRange low={rec.net_payable_low} high={rec.net_payable_high} />
            </dd>
          </div>
          <div className="rounded-md bg-slate-50 p-3">
            <dt className="text-xs text-slate-500">{t('rec.fraudScore')}</dt>
            <dd className="mt-1">
              <FraudScore score={rec.fraud_score} />
            </dd>
          </div>
        </dl>
      </div>

      <section aria-labelledby="reasons-heading">
        <h3 id="reasons-heading" className="mb-2 text-sm font-semibold text-slate-900">
          {t('rec.reasons')}
        </h3>
        <ol className="space-y-2">
          {rec.reasons.map((reason, index) => {
            const positive = reason.polarity === '+'
            return (
              <li key={`${reason.code}-${index}`} className="flex items-start gap-3 rounded-lg border border-slate-200 bg-white p-3">
                {positive ? (
                  <PlusCircle className="mt-0.5 size-5 shrink-0 text-pass-600" aria-hidden="true" />
                ) : (
                  <MinusCircle className={`mt-0.5 size-5 shrink-0 ${reason.severity === 'HIGH' || reason.severity === 'CRITICAL' ? 'text-fail-600' : 'text-warn-600'}`} aria-hidden="true" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-slate-900">
                    <span className="sr-only">{positive ? t('rec.supports') : t('rec.concern')}: </span>
                    {L(reason.title)}
                  </p>
                  <p className="text-sm text-slate-600">{L(reason.message)}</p>
                </div>
                <EvidenceButton evidence={reason.evidence} label={L(reason.title)} />
              </li>
            )
          })}
        </ol>
      </section>

      {rec.next_step ? (
        <section className="flex items-start gap-3 rounded-lg border border-accent-200 bg-accent-50 p-3">
          <ArrowRightCircle className="mt-0.5 size-5 shrink-0 text-accent-700" aria-hidden="true" />
          <div>
            <h3 className="text-xs font-semibold tracking-wide text-accent-800 uppercase">{t('rec.nextStep')}</h3>
            <p className="text-sm font-medium text-accent-900">{L(rec.next_step.text)}</p>
          </div>
        </section>
      ) : null}

      {rec.narrative ? (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-900">{t('rec.narrative')}</h3>
          <p className="text-sm leading-relaxed text-slate-700">{L(rec.narrative)}</p>
          <p className="mt-1 text-xs text-slate-500">{t('rec.narrativeSource', { source: rec.narrative_source ?? '—' })}</p>
        </section>
      ) : null}

      {rec.payable_breakdown ? <PayableBreakdownView breakdown={rec.payable_breakdown} /> : null}

      <details className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
        <summary className="cursor-pointer font-medium text-slate-800">{t('rec.versions')}</summary>
        <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <h4 className="mb-1 text-xs font-semibold text-slate-500 uppercase">{t('rec.models')}</h4>
            <dl className="space-y-1">
              {Object.entries(rec.model_versions ?? {}).map(([key, value]) => (
                <div key={key} className="flex gap-2 text-xs">
                  <dt className="w-28 shrink-0 text-slate-500">{key}</dt>
                  <dd className="min-w-0 font-mono break-words text-slate-800">{formatVersionValue(value)}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div>
            <h4 className="mb-1 text-xs font-semibold text-slate-500 uppercase">{t('rec.rules')}</h4>
            <dl className="space-y-1">
              {Object.entries(rec.rule_versions ?? {}).map(([key, value]) => (
                <div key={key} className="flex gap-2 text-xs">
                  <dt className="w-28 shrink-0 text-slate-500">{key}</dt>
                  <dd className="font-mono text-slate-800">v{value}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
        <p className="mt-3 text-xs text-slate-500">{t('rec.generated', { date: formatDateTime(rec.created_at, lang) })}</p>
      </details>
    </>
  )
}

function formatVersionValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>).filter(([, v]) => v !== null && v !== undefined && v !== '')
    return entries.length ? entries.map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`).join(', ') : '—'
  }
  return String(value)
}

function PayableBreakdownView({ breakdown }: { breakdown: PayableBreakdown }) {
  const { t, c, L } = useI18n()
  const { meta } = useWorkbench()
  const parts = breakdown.damage?.parts ?? []
  return (
    <section aria-labelledby="payable-heading" className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="payable-heading" className="text-sm font-semibold text-slate-900">
          {t('rec.breakdown')}
        </h3>
        {breakdown.damage ? <span className="text-xs text-slate-500">{t('rec.vehicleRegion', { vehicle: breakdown.damage.vehicle, region: breakdown.damage.region })}</span> : null}
      </div>
      {parts.length ? (
        <Table caption={t('rec.breakdown')}>
          <THead>
            <tr>
              <Th>{t('rec.col.part')}</Th>
              <Th align="right">{t('rec.col.parts')}</Th>
              <Th align="right">{t('rec.col.labour')}</Th>
              <Th align="right">{t('rec.col.paint')}</Th>
              <Th align="right">{t('rec.col.range')}</Th>
            </tr>
          </THead>
          <tbody>
            {parts.map((part) => (
              <tr key={part.part} className={part.gap ? 'bg-warn-50' : undefined}>
                <Td className="min-w-40">
                  <span className="font-medium" title={part.price_source ? t('rec.priceSource', { source: c('priceSource', part.price_source) }) : undefined}>
                    {L(meta?.parts[part.part]?.label, part.part)}
                  </span>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-600">
                    <StatusBadge kind="damageSeverity" value={part.severity} />
                    <span>{c('repairAction', part.action)}</span>
                    {part.gap ? <Badge tone="warn">{t('rec.priceGap')}</Badge> : null}
                  </div>
                </Td>
                <Td align="right">{part.parts_high ? <MoneyRange low={part.parts_low} high={part.parts_high} /> : '—'}</Td>
                <Td align="right">
                  <MoneyRange low={part.labor_low} high={part.labor_high} />
                </Td>
                <Td align="right">{part.paint ? <MoneyRange low={part.paint} high={part.paint} /> : '—'}</Td>
                <Td align="right" className="font-medium">
                  <MoneyRange low={part.low} high={part.high} />
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      ) : null}
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-lg border border-slate-200 bg-white p-3 text-sm sm:grid-cols-4">
        <div>
          <dt className="text-xs text-slate-500">{t('rec.basis')}</dt>
          <dd>{breakdown.basis ? c('payableBasis', breakdown.basis) : '—'}</dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">{t('rec.gross')}</dt>
          <dd>
            <MoneyRange low={breakdown.gross_low} high={breakdown.gross_high} />
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">{t('rec.deductible')}</dt>
          <dd>
            <MoneyRange low={breakdown.deductible_low} high={breakdown.deductible_high} />
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">{t('rec.net')}</dt>
          <dd className="font-semibold">
            <MoneyRange low={breakdown.net_low} high={breakdown.net_high} />
          </dd>
        </div>
        {breakdown.cap ? (
          <div>
            <dt className="text-xs text-slate-500">{t('rec.cap')}</dt>
            <dd>
              <Money value={breakdown.cap} />
            </dd>
          </div>
        ) : null}
        {breakdown.notes?.length ? (
          <div className="col-span-2 sm:col-span-3">
            <dt className="text-xs text-slate-500">{t('rec.notes')}</dt>
            <dd className="flex flex-wrap gap-1">
              {breakdown.notes.map((note) => (
                <Badge key={note} tone="info">
                  {c('payableNote', note)}
                </Badge>
              ))}
            </dd>
          </div>
        ) : null}
      </dl>
    </section>
  )
}

function DecisionHistory({ decisions }: { decisions: Decision[] }) {
  const { t, c, L, lang } = useI18n()
  return (
    <section aria-labelledby="decisions-heading">
      <h3 id="decisions-heading" className="mb-2 text-sm font-semibold text-slate-900">
        {t('wb.decisions')}
      </h3>
      <ul className="space-y-2">
        {[...decisions].reverse().map((d) => (
          <li key={d.id} className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{c('decisionType', d.decision_type)}</span>
              <StatusBadge kind="decision" value={d.status} />
              {d.amount_approved !== null ? <Money value={d.amount_approved} className="font-medium" /> : null}
              {d.agrees_with_recommendation === false ? <Badge tone="warn">{t('appr.differs')}</Badge> : d.agrees_with_recommendation ? <Badge tone="pass">{t('appr.agrees')}</Badge> : null}
            </div>
            <p className="mt-1 text-slate-700">{L(d.reason_label, d.reason_code)}</p>
            {d.notes ? <p className="mt-1 whitespace-pre-line text-slate-600">{d.notes}</p> : null}
            <p className="mt-1 text-xs text-slate-500">
              {t('appr.decidedBy', { name: d.decided_by ?? '—', role: c('role', d.decided_role), date: formatDateTime(d.created_at, lang) })}
              {d.approved_by ? ` · ${d.approved_by}${d.approval_note ? `: ${d.approval_note}` : ''}` : ''}
            </p>
          </li>
        ))}
      </ul>
    </section>
  )
}
