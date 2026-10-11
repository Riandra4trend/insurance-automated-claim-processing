import { Ban, CheckCheck, FolderOpen, Network, RotateCcw, ShieldAlert } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useOpenSiuCase, useReviewFlag, useUpdateSiuCase } from '../../../api/hooks'
import type { Flag, SiuCase, SiuStatus } from '../../../api/types'
import { useAuth } from '../../../auth/AuthContext'
import { Badge } from '../../../components/Badge'
import { Button, ButtonLink } from '../../../components/Button'
import { Card, CardBody, CardHeader } from '../../../components/Card'
import { Dialog } from '../../../components/Dialog'
import { EmptyState, MutationError } from '../../../components/Feedback'
import { AmountField, SelectField, TextareaField } from '../../../components/Field'
import { FraudScore } from '../../../components/FraudScore'
import { Money } from '../../../components/MoneyRange'
import { StatusBadge } from '../../../components/StatusBadge'
import { useToast } from '../../../components/Toast'
import { useI18n } from '../../../i18n'
import { formatDate, formatNumber } from '../../../lib/format'
import { useWorkbench } from './context'
import { EvidenceButton } from './EvidenceButton'

type FlagAction = { flag: Flag; status: 'CONFIRMED' | 'DISMISSED' | 'OPEN' }

/** Fraud flags with weights (CL-FR-60..64), SIU / supervisor review, link graph and the SIU case panel. */
export function FlagsTab() {
  const { claim } = useWorkbench()
  const { hasRole } = useAuth()
  const { t, L, c, lang } = useI18n()
  const [action, setAction] = useState<FlagAction | null>(null)
  const canReviewFlags = hasRole('siu', 'supervisor')
  const canSeeGraph = hasRole('siu', 'supervisor', 'officer')
  const flags = [...claim.flags].sort((a, b) => Number(b.critical) - Number(a.critical) || b.weight - a.weight)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex items-center gap-3">
          <span className="text-sm text-slate-600">{t('rec.fraudScore')}</span>
          <FraudScore score={claim.fraud_score} />
        </div>
        {canSeeGraph ? (
          <ButtonLink to={`/graph/${claim.id}`} size="sm" icon={<Network className="size-4" aria-hidden="true" />}>
            {t('flags.openGraph')}
          </ButtonLink>
        ) : null}
      </div>
      <p className="text-xs text-slate-500">{t('flags.neverDeclines')}</p>

      {flags.length === 0 ? (
        <EmptyState title={t('flags.empty')} />
      ) : (
        <ul className="space-y-2">
          {flags.map((flag) => (
            <li key={flag.id} className={`rounded-lg border bg-white p-3 ${flag.critical ? 'border-fail-200' : 'border-slate-200'}`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-900">
                    {flag.critical ? <ShieldAlert className="size-4 text-fail-600" aria-hidden="true" /> : null}
                    {L(flag.title)}
                  </p>
                  <p className="text-sm text-slate-600">{L(flag.message)}</p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    <StatusBadge kind="flag" value={flag.status} />
                    {flag.critical && flag.severity === 'CRITICAL' ? null : <StatusBadge kind="severity" value={flag.severity} />}
                    {flag.critical ? <Badge tone="fail">{t('flags.critical')}</Badge> : null}
                    <Badge tone="muted">{t('flags.weight', { w: formatNumber(flag.weight, lang) })}</Badge>
                    <Badge tone="muted">{c('flagCategory', flag.category)}</Badge>
                  </div>
                  {flag.review_note ? <p className="mt-1.5 text-xs text-slate-600 italic">“{flag.review_note}”</p> : null}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <EvidenceButton evidence={flag.evidence} label={L(flag.title)} />
                  {canReviewFlags && flag.status === 'OPEN' ? (
                    <>
                      <Button size="sm" icon={<CheckCheck className="size-3.5" aria-hidden="true" />} onClick={() => setAction({ flag, status: 'CONFIRMED' })}>
                        {t('flags.confirm')}
                      </Button>
                      <Button size="sm" icon={<Ban className="size-3.5" aria-hidden="true" />} onClick={() => setAction({ flag, status: 'DISMISSED' })}>
                        {t('flags.dismiss')}
                      </Button>
                    </>
                  ) : null}
                  {canReviewFlags && flag.status !== 'OPEN' ? (
                    <Button size="sm" icon={<RotateCcw className="size-3.5" aria-hidden="true" />} onClick={() => setAction({ flag, status: 'OPEN' })}>
                      {t('flags.reopen')}
                    </Button>
                  ) : null}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}

      <SiuPanel cases={claim.siu_cases} />
      <FlagReviewDialog action={action} onClose={() => setAction(null)} />
    </div>
  )
}

function FlagReviewDialog({ action, onClose }: { action: FlagAction | null; onClose: () => void }) {
  const { claim } = useWorkbench()
  const { t, L, c } = useI18n()
  const toast = useToast()
  const review = useReviewFlag(claim.id)
  const [note, setNote] = useState('')
  const [touched, setTouched] = useState(false)
  const needsNote = action?.status === 'DISMISSED'

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!action) return
    setTouched(true)
    if (needsNote && !note.trim()) return
    try {
      await review.mutateAsync({ flagId: action.flag.id, status: action.status, note: note.trim() || undefined })
      toast.success(t('flags.reviewed'))
      setNote('')
      setTouched(false)
      onClose()
    } catch {
      /* MutationError */
    }
  }

  return (
    <Dialog
      open={!!action}
      onClose={onClose}
      dismissible={!review.isPending}
      title={action ? t('flags.reviewTitle', { title: L(action.flag.title) }) : ''}
      description={action ? `${c('flagStatus', action.flag.status)} → ${c('flagStatus', action.status)}` : undefined}
    >
      <form id="flag-review" onSubmit={onSubmit} className="space-y-3">
        <TextareaField label={t('flags.note')} value={note} onChange={(e) => setNote(e.target.value)} rows={3} required={needsNote} optional={!needsNote} error={touched && needsNote && !note.trim() ? t('flags.noteRequired') : null} />
        <MutationError error={review.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose} disabled={review.isPending}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant={action?.status === 'CONFIRMED' ? 'danger' : 'primary'} loading={review.isPending}>
            {action ? (action.status === 'CONFIRMED' ? t('flags.confirm') : action.status === 'DISMISSED' ? t('flags.dismiss') : t('flags.reopen')) : ''}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

const SIU_UPDATE_STATUSES: SiuStatus[] = ['INVESTIGATING', 'CONFIRMED_FRAUD', 'CONFIRMED_LEAKAGE', 'CLEARED']

/** SIU case panel: open a case (SIU / supervisor) and record the investigation outcome (SIU). */
function SiuPanel({ cases }: { cases: SiuCase[] }) {
  const { claim } = useWorkbench()
  const { hasRole } = useAuth()
  const { t, L, lang } = useI18n()
  const toast = useToast()
  const openCase = useOpenSiuCase(claim.id)
  const [notes, setNotes] = useState('')
  const canOpen = hasRole('siu', 'supervisor')
  const canUpdate = hasRole('siu')
  const hasOpen = cases.some((x) => !x.closed_at)
  const flagLabel = (code: string) => {
    const flag = claim.flags.find((f) => f.code === code)
    return flag ? L(flag.title) : code
  }

  return (
    <Card labelledBy="siu-heading">
      <CardHeader id="siu-heading" title={t('siu.title')} level={3} />
      <CardBody className="space-y-4">
        {cases.length === 0 ? <p className="text-sm text-slate-600">{t('siu.noCases')}</p> : null}
        {cases.map((siuCase) => (
          <div key={siuCase.id} className="space-y-2 rounded-md border border-slate-200 p-3">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <StatusBadge kind="siu" value={siuCase.status} />
              <span className="text-xs text-slate-500">{t('siu.opened', { date: formatDate(siuCase.opened_at, lang) })}</span>
              {siuCase.closed_at ? <span className="text-xs text-slate-500">· {t('siu.closed', { date: formatDate(siuCase.closed_at, lang) })}</span> : null}
            </div>
            {siuCase.reason_codes?.length ? (
              <div className="flex flex-wrap items-center gap-1 text-xs">
                <span className="text-slate-500">{t('siu.reasonCodes')}:</span>
                {siuCase.reason_codes.map((code) => (
                  <Badge key={code} tone="muted">
                    {flagLabel(code)}
                  </Badge>
                ))}
              </div>
            ) : null}
            {siuCase.notes ? <p className="text-sm whitespace-pre-line text-slate-700">{siuCase.notes}</p> : null}
            {siuCase.outcome_note ? (
              <p className="text-sm text-slate-700">
                <span className="font-medium">{t('siu.outcomeNote')}:</span> {siuCase.outcome_note}
              </p>
            ) : null}
            {siuCase.leakage_amount !== null ? (
              <p className="text-sm text-slate-700">
                <span className="font-medium">{t('siu.leakage')}:</span> <Money value={siuCase.leakage_amount} />
              </p>
            ) : null}
            {canUpdate && !siuCase.closed_at ? <SiuUpdateForm siuCase={siuCase} /> : null}
          </div>
        ))}
        {canOpen && !hasOpen ? (
          <form
            className="space-y-2"
            onSubmit={async (e) => {
              e.preventDefault()
              try {
                await openCase.mutateAsync(notes.trim())
                toast.success(t('siu.caseOpened'))
                setNotes('')
              } catch {
                /* MutationError */
              }
            }}
          >
            <TextareaField label={t('siu.notes')} value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} optional maxLength={4000} />
            <MutationError error={openCase.error} />
            <Button type="submit" variant="primary" loading={openCase.isPending} icon={<FolderOpen className="size-4" aria-hidden="true" />}>
              {t('siu.openCase')}
            </Button>
          </form>
        ) : null}
      </CardBody>
    </Card>
  )
}

function SiuUpdateForm({ siuCase }: { siuCase: SiuCase }) {
  const { claim } = useWorkbench()
  const { t, c } = useI18n()
  const toast = useToast()
  const update = useUpdateSiuCase(claim.id)
  const [status, setStatus] = useState<SiuStatus>(siuCase.status === 'OPEN' ? 'INVESTIGATING' : siuCase.status)
  const [outcome, setOutcome] = useState('')
  const [leakage, setLeakage] = useState<number | null>(siuCase.leakage_amount)

  return (
    <form
      className="mt-2 space-y-3 border-t border-slate-200 pt-3"
      onSubmit={async (e) => {
        e.preventDefault()
        try {
          await update.mutateAsync({ caseId: siuCase.id, status, outcomeNote: outcome.trim() || undefined, leakageAmount: leakage })
          toast.success(t('siu.updated'))
          setOutcome('')
        } catch {
          /* MutationError */
        }
      }}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <SelectField label={t('siu.status')} value={status} onChange={(e) => setStatus(e.target.value as SiuStatus)} options={SIU_UPDATE_STATUSES.map((s) => ({ value: s, label: c('siuStatus', s) }))} />
        <AmountField label={t('siu.leakage')} value={leakage} onValueChange={setLeakage} optional />
      </div>
      <TextareaField label={t('siu.outcomeNote')} value={outcome} onChange={(e) => setOutcome(e.target.value)} rows={2} optional maxLength={4000} />
      <MutationError error={update.error} />
      <Button type="submit" variant="primary" size="sm" loading={update.isPending}>
        {t('siu.update')}
      </Button>
    </form>
  )
}
