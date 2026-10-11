import { useState } from 'react'
import type { Check } from '../../../api/types'
import { Badge } from '../../../components/Badge'
import { EmptyState } from '../../../components/Feedback'
import { CheckboxField } from '../../../components/Field'
import { StatusBadge } from '../../../components/StatusBadge'
import { useI18n } from '../../../i18n'
import { useWorkbench } from './context'
import { EvidenceButton } from './EvidenceButton'

const ORDER: Record<string, number> = { FAIL: 0, WARN: 1, INFO: 2, PASS: 3, NOT_EVALUATED: 4 }

/** Checks grouped by category, failures first (CL-FR-50/51). */
export function ChecksTab() {
  const { claim } = useWorkbench()
  const { t, c, L } = useI18n()
  const [hidePassed, setHidePassed] = useState(false)
  const checks = claim.checks
  const count = (status: string) => checks.filter((x) => x.status === status).length
  const visible = checks.filter((x) => !hidePassed || x.status !== 'PASS')

  const groups = new Map<string, Check[]>()
  for (const check of visible) {
    const list = groups.get(check.category) ?? []
    list.push(check)
    groups.set(check.category, list)
  }
  const ordered = [...groups.entries()]
    .map(([category, list]) => [category, [...list].sort((a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9))] as const)
    .sort((a, b) => (ORDER[a[1][0].status] ?? 9) - (ORDER[b[1][0].status] ?? 9) || a[0].localeCompare(b[0]))

  if (!checks.length) return <EmptyState title={t('checks.empty')} />
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-700">{t('checks.counts', { fail: count('FAIL'), warn: count('WARN'), info: count('INFO'), pass: count('PASS') })}</p>
        <CheckboxField label={t('checks.hidePassed')} checked={hidePassed} onChange={(e) => setHidePassed(e.target.checked)} />
      </div>
      {ordered.map(([category, list]) => (
        <section key={category} aria-labelledby={`cat-${category}`}>
          <h3 id={`cat-${category}`} className="mb-2 text-xs font-semibold tracking-wide text-slate-600 uppercase">
            {c('checkCategory', category)}
          </h3>
          <ul className="space-y-2">
            {list.map((check) => (
              <li key={check.id} className="flex items-start gap-3 rounded-lg border border-slate-200 bg-white p-3">
                <div className="w-28 shrink-0">
                  <StatusBadge kind="check" value={check.status} />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-900">
                    {L(check.title)}
                    {check.hard && check.status === 'FAIL' ? <Badge tone="fail">{t('checks.hard')}</Badge> : null}
                  </p>
                  <p className="text-sm text-slate-600">{L(check.message)}</p>
                  {check.rule_key ? <p className="mt-0.5 text-xs text-slate-400">{t('checks.rule', { key: check.rule_key, version: check.rule_version ?? '—' })}</p> : null}
                </div>
                <EvidenceButton evidence={check.evidence} label={L(check.title)} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}
