import { ClipboardCheck, ExternalLink, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useClaimDetail, useCompleteSurvey, useMeta, useSurveys } from '../../api/hooks'
import type { DamageInput, DamageSeverity, SurveyListItem } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button, ButtonLink, IconButton } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { EmptyState, ErrorState, MutationError } from '../../components/Feedback'
import { AmountField, SelectField, TextareaField } from '../../components/Field'
import { PageContainer, PageHeader } from '../../components/Layout'
import { Money } from '../../components/MoneyRange'
import { StatusBadge } from '../../components/StatusBadge'
import { DataTable } from '../../components/Table'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { formatDateTime, parseDate } from '../../lib/format'

/** Surveyor work list (supervisors see all surveys) and the inspection report form. */
export function SurveysPage() {
  const { t, c, lang } = useI18n()
  const surveys = useSurveys()
  const [active, setActive] = useState<SurveyListItem | null>(null)
  const now = Date.now()

  return (
    <PageContainer>
      <PageHeader title={t('surv.title')} subtitle={t('surv.subtitle')} />
      {surveys.error ? (
        <ErrorState error={surveys.error} onRetry={() => surveys.refetch()} />
      ) : (
        <DataTable
          caption={t('surv.title')}
          rows={surveys.data?.items}
          loading={surveys.isLoading}
          rowKey={(s) => s.id}
          empty={<EmptyState icon={<ClipboardCheck />} title={t('surv.empty')} />}
          columns={[
            {
              key: 'claim',
              header: t('col.claim'),
              cell: (s) =>
                s.claim ? (
                  <div>
                    <Link to={`/work/${s.claim.id}`} className="link font-semibold">
                      {s.claim.claim_number}
                    </Link>
                    <p className="text-xs text-slate-500">{c('claimType', s.claim.claim_type)}</p>
                  </div>
                ) : (
                  '—'
                ),
            },
            { key: 'reason', header: t('col.reason'), cell: (s) => c('surveyReason', s.reason) },
            {
              key: 'due',
              header: t('col.due'),
              cell: (s) => {
                const overdue = s.status === 'ASSIGNED' && (parseDate(s.due_at)?.getTime() ?? Infinity) < now
                return (
                  <span className="flex flex-wrap items-center gap-1.5">
                    {formatDateTime(s.due_at, lang)}
                    {overdue ? <Badge tone="fail">{t('surv.overdue')}</Badge> : null}
                  </span>
                )
              },
            },
            { key: 'status', header: t('col.status'), cell: (s) => <StatusBadge kind="survey" value={s.status} /> },
            {
              key: 'report',
              header: t('surv.findings'),
              cell: (s) =>
                s.report ? (
                  <div className="max-w-64 text-xs text-slate-600">
                    <p className="truncate" title={String(s.report.summary ?? '')}>
                      {t('surv.report', { summary: String(s.report.summary ?? '—') })}
                    </p>
                    <p>
                      {t('surv.findingsAdded', { n: Number(s.report.findings_added ?? 0) })}
                      {typeof s.report.estimated_cost === 'number' ? (
                        <>
                          {' · '}
                          <Money value={s.report.estimated_cost} />
                        </>
                      ) : null}
                    </p>
                  </div>
                ) : (
                  <span className="text-slate-400">—</span>
                ),
            },
            {
              key: 'actions',
              header: <span className="sr-only">{t('common.actions')}</span>,
              align: 'right',
              cell: (s) => (
                <div className="flex justify-end gap-2">
                  {s.claim ? (
                    <ButtonLink to={`/work/${s.claim.id}`} size="sm" icon={<ExternalLink className="size-3.5" aria-hidden="true" />}>
                      {t('surv.openClaim')}
                    </ButtonLink>
                  ) : null}
                  {s.status === 'ASSIGNED' ? (
                    <Button size="sm" variant="primary" onClick={() => setActive(s)}>
                      {t('surv.complete')}
                    </Button>
                  ) : null}
                </div>
              ),
            },
          ]}
        />
      )}
      <Dialog open={!!active} onClose={() => setActive(null)} title={active ? t('surv.completeTitle', { claim: active.claim?.claim_number ?? '' }) : ''} size="lg">
        {active ? <SurveyReportForm survey={active} onDone={() => setActive(null)} /> : null}
      </Dialog>
    </PageContainer>
  )
}

interface FindingRow {
  part: string
  damage_type: string
  severity: string
  page_id: string
}

const EMPTY_ROW: FindingRow = { part: '', damage_type: '', severity: '', page_id: '' }

function SurveyReportForm({ survey, onDone }: { survey: SurveyListItem; onDone: () => void }) {
  const { t, L, c } = useI18n()
  const toast = useToast()
  const meta = useMeta()
  const claimId = survey.claim?.id
  const detail = useClaimDetail(claimId)
  const complete = useCompleteSurvey()
  const [summary, setSummary] = useState('')
  const [cost, setCost] = useState<number | null>(null)
  const [rows, setRows] = useState<FindingRow[]>([])
  const [touched, setTouched] = useState(false)

  const parts = Object.entries(meta.data?.parts ?? {})
    .map(([code, info]) => ({ value: code, label: L(info.label) }))
    .sort((a, b) => a.label.localeCompare(b.label))
  const types = Object.entries(meta.data?.damage_types ?? {}).map(([code, label]) => ({ value: code, label: L(label) }))
  const photos = (detail.data?.pages ?? []).filter((p) => p.is_photo)
  const rowsValid = rows.every((r) => r.part && r.damage_type)
  const summaryValid = summary.trim().length >= 3

  const update = (index: number, patch: Partial<FindingRow>) => setRows((list) => list.map((row, i) => (i === index ? { ...row, ...patch } : row)))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (!summaryValid || !rowsValid || !claimId) return
    const findings: DamageInput[] = rows.map((r) => ({
      part: r.part,
      damage_type: r.damage_type,
      severity: (r.severity || undefined) as DamageSeverity | undefined,
      page_id: r.page_id || undefined,
    }))
    try {
      await complete.mutateAsync({ surveyId: survey.id, claimId, body: { summary: summary.trim(), estimated_cost: cost, findings } })
      toast.success(t('surv.completed'))
      onDone()
    } catch {
      /* MutationError */
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <TextareaField label={t('surv.summary')} value={summary} onChange={(e) => setSummary(e.target.value)} rows={4} required maxLength={4000} hint={t('surv.summaryHint')} error={touched && !summaryValid ? t('surv.summaryHint') : null} />
      <AmountField label={t('surv.cost')} value={cost} onValueChange={setCost} optional />
      <fieldset className="space-y-2">
        <legend className="form-label">{t('surv.findings')}</legend>
        {rows.length === 0 ? <p className="text-sm text-slate-500">{t('surv.noFindings')}</p> : null}
        {rows.map((row, index) => (
          <div key={index} className="grid grid-cols-1 items-end gap-2 rounded-md border border-slate-200 p-3 sm:grid-cols-[1fr_1fr_0.8fr_1fr_auto]">
            <SelectField label={t('dmg.part')} value={row.part} onChange={(e) => update(index, { part: e.target.value })} options={parts} placeholder={t('common.select')} required error={touched && !row.part ? t('common.fieldRequired') : null} />
            <SelectField label={t('dmg.type')} value={row.damage_type} onChange={(e) => update(index, { damage_type: e.target.value })} options={types} placeholder={t('common.select')} required error={touched && !row.damage_type ? t('common.fieldRequired') : null} />
            <SelectField
              label={t('dmg.severity')}
              value={row.severity}
              onChange={(e) => update(index, { severity: e.target.value })}
              options={['MINOR', 'MODERATE', 'SEVERE'].map((s) => ({ value: s, label: c('damageSeverity', s) }))}
              placeholder={t('surv.severityAuto')}
            />
            <SelectField
              label={t('surv.pageOptional')}
              value={row.page_id}
              onChange={(e) => update(index, { page_id: e.target.value })}
              options={photos.map((p, i) => ({ value: p.id, label: `${i + 1}. ${p.viewpoint ? c('viewpoint', p.viewpoint) : t('ev.page', { n: p.page_index + 1 })}` }))}
              placeholder="—"
            />
            <IconButton label={t('surv.removeFinding', { n: index + 1 })} icon={<Trash2 className="size-4" aria-hidden="true" />} onClick={() => setRows((list) => list.filter((_, i) => i !== index))} className="mb-1" />
          </div>
        ))}
        <Button size="sm" icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setRows((list) => [...list, { ...EMPTY_ROW }])}>
          {t('surv.addFinding')}
        </Button>
      </fieldset>
      <MutationError error={complete.error} />
      <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
        <Button onClick={onDone} disabled={complete.isPending}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary" loading={complete.isPending}>
          {t('surv.submit')}
        </Button>
      </div>
    </form>
  )
}
