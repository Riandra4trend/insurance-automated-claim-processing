import { ArrowLeft, BadgeCheck, Download, Loader2, Mail, PencilLine, RotateCcw, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useClaimStatus, useMeta, useUploadFiles, useWithdrawClaim } from '../../api/hooks'
import type { RetakeRequest } from '../../api/types'
import { Button, ButtonLink } from '../../components/Button'
import { Card, CardBody, CardHeader, KeyValue } from '../../components/Card'
import { ChecklistView, IssueList } from '../../components/ChecklistView'
import { ConfirmDialog } from '../../components/Dialog'
import { Callout, EmptyState, ErrorState, SkeletonCard } from '../../components/Feedback'
import { TextareaField } from '../../components/Field'
import { DOCUMENT_ACCEPT, FileUpload, PHOTO_ACCEPT } from '../../components/FileUpload'
import { PageContainer, PageHeader } from '../../components/Layout'
import { Money } from '../../components/MoneyRange'
import { StatusBadge } from '../../components/StatusBadge'
import { Stepper } from '../../components/Stepper'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { formatBytes, formatDate, formatDateTime } from '../../lib/format'

/** Policyholder claim page: progress, what is still needed (with upload), insurer messages, files, withdraw. */
export function ClaimStatusPage() {
  const { claimId } = useParams()
  const { t, c, L, lang } = useI18n()
  const toast = useToast()
  const meta = useMeta()
  const status = useClaimStatus(claimId, { pollMs: (data) => (data?.processing ? 3000 : false) })
  const withdraw = useWithdrawClaim(claimId ?? '')
  const [withdrawOpen, setWithdrawOpen] = useState(false)
  const [reason, setReason] = useState('')

  const back = (
    <Link to="/my/claims" className="link inline-flex items-center gap-1 text-sm">
      <ArrowLeft className="size-4" aria-hidden="true" />
      {t('portal.title')}
    </Link>
  )

  if (status.isLoading) {
    return (
      <PageContainer width="narrow">
        <SkeletonCard rows={3} />
        <div className="mt-4">
          <SkeletonCard rows={5} />
        </div>
      </PageContainer>
    )
  }
  if (status.error || !status.data) {
    return (
      <PageContainer width="narrow">
        <PageHeader title={t('portal.title')} back={back} />
        <ErrorState error={status.error} onRetry={() => status.refetch()} />
      </PageContainer>
    )
  }

  const claim = status.data
  const steps = claim.stages.map((s) => c('stage', s))
  const missing = (claim.checklist?.items ?? []).filter((i) => i.required && i.status === 'MISSING')
  const needsSomething = claim.can_upload && (missing.length > 0 || claim.retake_requests.length > 0)

  return (
    <PageContainer width="narrow">
      <PageHeader
        title={t('status.title', { number: claim.claim_number })}
        subtitle={`${c('claimType', claim.claim_type)} · ${t('portal.incident', { date: formatDate(claim.incident_date, lang) })}`}
        back={back}
        actions={<StatusBadge kind="claim" value={claim.status} label={claim.status_label} />}
      />

      <div className="space-y-4">
        <Card>
          <CardBody className="space-y-4">
            {claim.status !== 'WITHDRAWN' ? <Stepper steps={steps} current={Math.max(0, claim.stage - 1)} allComplete={claim.stage >= 3} label={t('status.stepper')} /> : null}
            {claim.processing ? (
              <p className="flex items-center gap-2 text-sm text-info-700" role="status">
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                {t('status.processing')}
              </p>
            ) : null}
            {claim.status === 'DRAFT' ? (
              <Callout
                tone="warn"
                title={t('portal.action.draft')}
                action={
                  <ButtonLink to={`/my/claims/new?claim=${claim.id}&step=3`} variant="primary" size="sm" icon={<PencilLine className="size-4" aria-hidden="true" />}>
                    {t('status.continueDraft')}
                  </ButtonLink>
                }
              />
            ) : null}
            {claim.approved_amount !== null ? (
              <div className="flex items-center gap-3 rounded-lg border border-pass-200 bg-pass-50 p-4">
                <BadgeCheck className="size-8 shrink-0 text-pass-700" aria-hidden="true" />
                <div>
                  <p className="text-sm text-pass-800">{t('status.approvedAmount')}</p>
                  <p className="text-2xl font-semibold text-pass-800">
                    <Money value={claim.approved_amount} />
                  </p>
                </div>
              </div>
            ) : null}
          </CardBody>
        </Card>

        {claim.status !== 'DRAFT' ? (
          <Card labelledBy="needed-heading">
            <CardHeader id="needed-heading" title={t('status.missing.title')} />
            <CardBody className="space-y-4">
              {!needsSomething ? <p className="text-sm text-slate-600">{t('status.nothingNeeded')}</p> : null}
              {missing.length > 0 && claim.can_upload ? (
                <ChecklistView claimId={claim.id} checklist={claim.checklist} files={claim.files} canUpload={claim.can_upload} filter="missing" maxFileMb={meta.data?.limits.max_file_mb} />
              ) : null}
              {claim.retake_requests.length > 0 && claim.can_upload ? (
                <div>
                  <h3 className="mb-2 text-sm font-semibold text-slate-900">{t('status.retakes.title')}</h3>
                  <ul className="space-y-2">
                    {claim.retake_requests.map((request) => (
                      <RetakeRow key={request.file_id} claimId={claim.id} request={request} onDone={() => toast.success(t('checklist.received', { name: request.filename }))} />
                    ))}
                  </ul>
                </div>
              ) : null}
            </CardBody>
          </Card>
        ) : null}

        <Card labelledBy="messages-heading">
          <CardHeader id="messages-heading" title={t('status.messages.title')} />
          <CardBody>
            {claim.messages.length === 0 ? (
              <p className="text-sm text-slate-600">{t('status.messages.empty')}</p>
            ) : (
              <ul className="space-y-3">
                {claim.messages.map((message) => (
                  <li key={message.id} className="rounded-md border border-slate-200 p-3">
                    <p className="flex items-start gap-2 font-medium text-slate-900">
                      <Mail className="mt-0.5 size-4 shrink-0 text-slate-500" aria-hidden="true" />
                      {L(message.subject)}
                    </p>
                    <p className="mt-0.5 text-xs text-slate-500">{t('status.sentAt', { date: formatDateTime(message.sent_at, lang) })}</p>
                    <p className="mt-2 text-sm whitespace-pre-line text-slate-700">{L(message.body)}</p>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        <Card labelledBy="details-heading">
          <CardHeader id="details-heading" title={t('status.details')} />
          <CardBody>
            <KeyValue
              items={[
                { label: t('claim.policyNumber'), value: claim.policy_number ?? '—' },
                { label: t('claim.incidentDate'), value: `${formatDate(claim.incident_date, lang)}${claim.incident_time ? `, ${claim.incident_time}` : ''}` },
                { label: t('claim.peril'), value: c('peril', claim.peril) },
                { label: t('claim.incidentLocation'), value: claim.incident_location ?? '—' },
                { label: t('claim.driverName'), value: claim.driver_name ?? '—' },
                { label: t('claim.workshop'), value: claim.workshop_name ?? '—' },
                { label: t('claim.submittedAt'), value: formatDateTime(claim.submitted_at, lang) },
              ]}
            />
            {claim.narrative ? <p className="mt-4 rounded-md bg-slate-50 p-3 text-sm whitespace-pre-line text-slate-700">{claim.narrative}</p> : null}
          </CardBody>
        </Card>

        <Card labelledBy="files-heading">
          <CardHeader id="files-heading" title={t('status.files.title')} />
          <CardBody>
            {claim.files.length === 0 ? (
              <EmptyState title={t('status.files.empty')} />
            ) : (
              <ul className="divide-y divide-slate-100">
                {claim.files.map((file) => (
                  <li key={file.id} className="flex items-center justify-between gap-3 py-2">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-900">{file.filename}</p>
                      <p className="text-xs text-slate-500">
                        {file.declared_slot ? L(claim.photo_guidance[file.declared_slot]?.label) : file.declared_type ? L(meta.data?.doc_types[file.declared_type], file.declared_type) : '—'} · {formatBytes(file.size_bytes, lang)} ·{' '}
                        {formatDateTime(file.uploaded_at, lang)}
                      </p>
                    </div>
                    <a href={file.download_url} target="_blank" rel="noreferrer" className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50">
                      <Download className="size-3.5" aria-hidden="true" />
                      {t('common.download')}
                      <span className="sr-only">{file.filename}</span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        {claim.can_withdraw ? (
          <div className="flex justify-end">
            <Button variant="danger" icon={<Undo2 className="size-4" aria-hidden="true" />} onClick={() => setWithdrawOpen(true)}>
              {t('status.withdraw')}
            </Button>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={withdrawOpen}
        onClose={() => setWithdrawOpen(false)}
        title={t('status.withdrawTitle', { number: claim.claim_number })}
        confirmLabel={t('status.withdraw')}
        confirmVariant="danger"
        onConfirm={async () => {
          await withdraw.mutateAsync(reason.trim() || null)
          toast.success(t('status.withdrawn'))
          setReason('')
        }}
      >
        <p>{t('status.withdrawBody')}</p>
        <TextareaField label={t('status.withdrawReason')} value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={1000} />
      </ConfirmDialog>
    </PageContainer>
  )
}

function RetakeRow({ claimId, request, onDone }: { claimId: string; request: RetakeRequest; onDone: () => void }) {
  const { t, L } = useI18n()
  const toast = useToast()
  const upload = useUploadFiles(claimId)
  const photo = !!request.slot
  return (
    <li>
      <Callout
        tone="warn"
        title={request.filename}
        action={
          <FileUpload
            label={photo ? t('checklist.retake') : t('checklist.reupload')}
            icon={<RotateCcw className="size-4" aria-hidden="true" />}
            accept={photo ? PHOTO_ACCEPT : DOCUMENT_ACCEPT}
            capture={photo ? 'environment' : undefined}
            loading={upload.isPending}
            onFiles={async (files) => {
              try {
                const result = await upload.mutateAsync({ files: files.slice(0, 1), declaredType: request.declared_type, declaredSlot: request.slot, replacesFileId: request.file_id })
                const first = result.results[0]
                if (first && !first.ok) toast.error(null, t('checklist.uploadFailed', { name: first.filename, error: L(first.error.message) }))
                else onDone()
              } catch (error) {
                toast.error(error)
              }
            }}
          />
        }
      >
        {request.issues.length ? <IssueList issues={request.issues} /> : null}
      </Callout>
    </li>
  )
}
