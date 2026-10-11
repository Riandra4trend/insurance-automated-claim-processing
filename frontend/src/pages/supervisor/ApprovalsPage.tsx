import { CheckCircle2, ExternalLink, Stamp, Undo2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { isApiError } from '../../api/client'
import { useApprovalsQueue, useReviewDecision } from '../../api/hooks'
import type { ApprovalItem } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Badge } from '../../components/Badge'
import { Button, ButtonLink } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { Callout, EmptyState, ErrorState, MutationError, SkeletonCard } from '../../components/Feedback'
import { AmountField, TextareaField } from '../../components/Field'
import { FraudScore } from '../../components/FraudScore'
import { PageContainer, PageHeader } from '../../components/Layout'
import { Money, MoneyRange } from '../../components/MoneyRange'
import { SlaChip } from '../../components/SlaChip'
import { StatusBadge } from '../../components/StatusBadge'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { formatDateTime, formatIDR } from '../../lib/format'

type Action = { item: ApprovalItem; approve: boolean }

/** Supervisor / committee sign-off queue (CL-FR-72/73): approve, override the amount, or send back with a note. */
export function ApprovalsPage() {
  const { t } = useI18n()
  const queue = useApprovalsQueue()
  const [action, setAction] = useState<Action | null>(null)
  const items = (queue.data?.items ?? []).filter((item) => item.pending_decision)

  return (
    <PageContainer>
      <PageHeader title={t('appr.title')} subtitle={t('appr.subtitle')} />
      {queue.isLoading ? (
        <div className="space-y-3">
          <SkeletonCard rows={3} />
          <SkeletonCard rows={3} />
        </div>
      ) : queue.error ? (
        <ErrorState error={queue.error} onRetry={() => queue.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState icon={<Stamp />} title={t('appr.empty')} />
      ) : (
        <ul className="space-y-3">
          {items.map((item) => (
            <ApprovalCard key={item.id} item={item} onAction={setAction} />
          ))}
        </ul>
      )}
      <ReviewDialog action={action} onClose={() => setAction(null)} />
    </PageContainer>
  )
}

function ApprovalCard({ item, onAction }: { item: ApprovalItem; onAction: (action: Action) => void }) {
  const { t, c, L, lang } = useI18n()
  const { user } = useAuth()
  const d = item.pending_decision
  if (!d) return null
  const own = !!user && d.decided_by === user.full_name
  return (
    <li className="card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/work/${item.id}`} className="link text-base font-semibold">
              {item.claim_number}
            </Link>
            <StatusBadge kind="claim" value={item.status} label={item.status_label} />
            <span className="text-sm text-slate-600">{c('claimType', item.claim_type)}</span>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-600">
            <span className="flex items-center gap-1.5">
              {t('appr.recommendation')}:
              {item.recommendation_status ? <StatusBadge kind="recommendation" value={item.recommendation_status} label={item.recommendation_title} /> : '—'}
            </span>
            <span>
              {t('col.netPayable')}: <MoneyRange low={item.net_payable_low} high={item.net_payable_high} className="font-medium text-slate-800" />
            </span>
            <span className="flex items-center gap-1.5">
              {t('col.fraud')}: <FraudScore score={item.fraud_score} compact />
            </span>
            <SlaChip dueAt={item.sla_due_at} paused={item.sla_paused} breached={item.sla_breached} />
          </div>
        </div>
        <ButtonLink to={`/work/${item.id}`} size="sm" icon={<ExternalLink className="size-4" aria-hidden="true" />}>
          {t('common.open')}
        </ButtonLink>
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-[1fr_auto]">
        <div className="space-y-1 text-sm">
          <p className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-900">{c('decisionType', d.decision_type)}</span>
            {d.amount_approved !== null ? <Money value={d.amount_approved} className="font-semibold text-slate-900" /> : null}
            <Badge tone="warn">{t('appr.requiredRole', { role: c('role', d.required_approval_role) })}</Badge>
            {d.agrees_with_recommendation === true ? (
              <Badge tone="pass" icon={<CheckCircle2 />}>
                {t('appr.agrees')}
              </Badge>
            ) : d.agrees_with_recommendation === false ? (
              <Badge tone="warn">{t('appr.differs')}</Badge>
            ) : (
              <Badge tone="muted">{t('appr.noRecommendation')}</Badge>
            )}
          </p>
          <p className="text-slate-700">
            {t('col.reason')}: {L(d.reason_label, d.reason_code)}
          </p>
          {d.notes ? <p className="whitespace-pre-line text-slate-700">“{d.notes}”</p> : null}
          {d.requested_items?.length ? <p className="text-slate-600">{t('appr.requestedItems', { items: d.requested_items.map((item) => (typeof item === 'string' ? item : L(item))).join(', ') })}</p> : null}
          <p className="text-xs text-slate-500">{t('appr.decidedBy', { name: d.decided_by ?? '—', role: c('role', d.decided_role), date: formatDateTime(d.created_at, lang) })}</p>
        </div>
        <div className="flex flex-wrap items-start gap-2 sm:flex-col sm:items-stretch">
          <Button variant="success" icon={<CheckCircle2 className="size-4" aria-hidden="true" />} onClick={() => onAction({ item, approve: true })} disabled={own}>
            {t('appr.approve')}
          </Button>
          <Button icon={<Undo2 className="size-4" aria-hidden="true" />} onClick={() => onAction({ item, approve: false })} disabled={own}>
            {t('appr.sendBack')}
          </Button>
        </div>
      </div>
      {own ? (
        <Callout tone="info" className="mt-3">
          {t('appr.fourEyes')}
        </Callout>
      ) : null}
    </li>
  )
}

function ReviewDialog({ action, onClose }: { action: Action | null; onClose: () => void }) {
  const { t, lang } = useI18n()
  const toast = useToast()
  const review = useReviewDecision()
  const [note, setNote] = useState('')
  const [override, setOverride] = useState<number | null>(null)
  const [touched, setTouched] = useState(false)
  const d = action?.item.pending_decision
  const isApprove = !!action?.approve
  const showOverride = isApprove && d?.decision_type === 'APPROVE'

  function close() {
    setNote('')
    setOverride(null)
    setTouched(false)
    review.reset()
    onClose()
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!action || !d) return
    setTouched(true)
    if (!isApprove && !note.trim()) return
    try {
      await review.mutateAsync({ decisionId: d.id, approve: isApprove, note: note.trim() || undefined, amountOverride: showOverride ? override : null })
      toast.success(isApprove ? t('appr.approved') : t('appr.sentBack'))
      close()
    } catch {
      /* shown below */
    }
  }

  const fourEyes = isApiError(review.error) && review.error.code === 'FOUR_EYES'
  return (
    <Dialog
      open={!!action}
      onClose={close}
      dismissible={!review.isPending}
      title={action ? (isApprove ? t('appr.approveTitle', { number: action.item.claim_number }) : t('appr.sendBackTitle', { number: action.item.claim_number })) : ''}
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {showOverride && d ? (
          <AmountField label={t('appr.override')} value={override} onValueChange={setOverride} hint={t('appr.overrideHint', { amount: formatIDR(d.amount_approved, lang) })} optional />
        ) : null}
        <TextareaField
          label={t('appr.note')}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={3}
          required={!isApprove}
          optional={isApprove}
          error={touched && !isApprove && !note.trim() ? t('appr.noteRequired') : null}
        />
        {fourEyes ? (
          <Callout tone="fail" role="alert">
            {t('appr.fourEyes')}
          </Callout>
        ) : (
          <MutationError error={review.error} />
        )}
        <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
          <Button onClick={close} disabled={review.isPending}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant={isApprove ? 'success' : 'primary'} loading={review.isPending}>
            {isApprove ? t('appr.approve') : t('appr.sendBack')}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
