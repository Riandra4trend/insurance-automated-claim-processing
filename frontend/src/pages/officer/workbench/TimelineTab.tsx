import { useTimeline } from '../../../api/hooks'
import type { PipelineRun } from '../../../api/types'
import { ErrorState, SkeletonLines } from '../../../components/Feedback'
import { StatusBadge } from '../../../components/StatusBadge'
import { hasCodeLabel, humanize, useI18n } from '../../../i18n'
import { formatDateTime, formatMs } from '../../../lib/format'
import { useWorkbench } from './context'

export function summarizeDetails(details: Record<string, unknown> | null | undefined): string {
  if (!details) return ''
  return Object.entries(details)
    .filter(([, v]) => v !== null && v !== undefined && v !== '' && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
    .join(' · ')
}

/** Audit events and pipeline runs with step timings. */
export function TimelineTab() {
  const { claim } = useWorkbench()
  const { t } = useI18n()
  const timeline = useTimeline(claim.id)

  if (timeline.isLoading) return <SkeletonLines lines={8} />
  if (timeline.error || !timeline.data) return <ErrorState error={timeline.error} onRetry={() => timeline.refetch()} />
  const { events, pipeline_runs: runs } = timeline.data

  return (
    <div className="space-y-6">
      <section aria-labelledby="runs-heading">
        <h3 id="runs-heading" className="mb-2 text-sm font-semibold text-slate-900">
          {t('tl.runs')}
        </h3>
        {runs.length === 0 ? <p className="text-sm text-slate-600">{t('tl.emptyRuns')}</p> : null}
        <ul className="space-y-3">
          {[...runs].reverse().map((run) => (
            <PipelineRunItem key={run.id} run={run} />
          ))}
        </ul>
      </section>

      <section aria-labelledby="events-heading">
        <h3 id="events-heading" className="mb-2 text-sm font-semibold text-slate-900">
          {t('tl.events')}
        </h3>
        {events.length === 0 ? <p className="text-sm text-slate-600">{t('tl.emptyEvents')}</p> : null}
        <ol className="relative space-y-3 border-l border-slate-200 pl-4">
          {[...events].reverse().map((event, index) => (
            <TimelineEventItem key={`${event.at}-${index}`} at={event.at} action={event.action} actor={event.actor} details={summarizeDetails(event.details)} />
          ))}
        </ol>
      </section>
    </div>
  )
}

function TimelineEventItem({ at, action, actor, details }: { at: string; action: string; actor: string; details: string }) {
  const { t, c, lang } = useI18n()
  return (
    <li className="relative">
      <span className="absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-white bg-slate-400" aria-hidden="true" />
      <p className="text-sm font-medium text-slate-900">{hasCodeLabel('auditAction', action) ? c('auditAction', action) : humanize(action)}</p>
      <p className="text-xs text-slate-500">
        {formatDateTime(at, lang)} · {actor === 'system' ? t('tl.system') : actor}
      </p>
      {details ? <p className="mt-0.5 text-xs break-words text-slate-600">{details}</p> : null}
    </li>
  )
}

function PipelineRunItem({ run }: { run: PipelineRun }) {
  const { t, lang } = useI18n()
  const steps = run.steps ?? []
  const total = Math.max(1, ...steps.map((s) => s.ms ?? 0))
  return (
    <li className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-slate-900">{run.kind}</span>
          <StatusBadge kind="pipeline" value={run.status} />
          {run.trigger ? <span className="text-xs text-slate-500">{t('tl.trigger', { trigger: run.trigger })}</span> : null}
        </div>
        <span className="text-xs text-slate-500 tabular">
          {formatDateTime(run.started_at, lang)} · {formatMs(run.duration_ms, lang)}
        </span>
      </div>
      {steps.length ? (
        <table className="mt-2 w-full text-xs">
          <caption className="sr-only">{t('tl.stepTimings')}</caption>
          <tbody>
            {steps.map((step) => (
              <tr key={step.name}>
                <th scope="row" className="w-28 py-0.5 pr-2 text-left font-normal text-slate-600">
                  {step.name}
                </th>
                <td className="py-0.5">
                  <span className="flex items-center gap-2">
                    <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
                      <span className={`block h-full rounded-full ${step.status === 'FAILED' ? 'bg-fail-500' : step.status === 'DONE' ? 'bg-accent-500' : 'bg-slate-400'}`} style={{ width: `${Math.max(2, ((step.ms ?? 0) / total) * 100)}%` }} />
                    </span>
                    <span className="w-16 text-right text-slate-700 tabular">{formatMs(step.ms, lang)}</span>
                    {step.status !== 'DONE' ? <span className="text-slate-500">{step.status}</span> : null}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {run.error ? <pre className="mt-2 overflow-x-auto rounded bg-fail-50 p-2 text-xs whitespace-pre-wrap text-fail-800">{run.error}</pre> : null}
    </li>
  )
}
