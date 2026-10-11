import { AlertCircle, ChevronRight, FilePlus2, Inbox } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useClaims, useClaimStatuses } from '../../api/hooks'
import type { ClaimSummary, CustomerStatus } from '../../api/types'
import { ButtonLink } from '../../components/Button'
import { EmptyState, ErrorState, SkeletonCard } from '../../components/Feedback'
import { PageContainer, PageHeader } from '../../components/Layout'
import { StatusBadge } from '../../components/StatusBadge'
import { useI18n } from '../../i18n'
import { formatDate } from '../../lib/format'

const FINAL = new Set(['APPROVED', 'DECLINED', 'WITHDRAWN', 'CLOSED'])

/** "Action needed" hints from the customer status view (missing documents, retakes, information requests). */
function actionHints(claim: ClaimSummary, status: CustomerStatus | undefined, t: ReturnType<typeof useI18n>['t']): string[] {
  if (claim.status === 'DRAFT') return [t('portal.action.draft')]
  const hints: string[] = []
  if (claim.status === 'INFO_REQUESTED') hints.push(t('portal.action.info'))
  if (status) {
    const missing = status.checklist?.items.filter((i) => i.required && i.status === 'MISSING').length ?? 0
    if (missing && status.can_upload) hints.push(t('portal.action.missing', { count: missing }))
    if (status.retake_requests.length && status.can_upload) hints.push(t('portal.action.retake', { count: status.retake_requests.length }))
  }
  return hints
}

/** Policyholder home: own claims with status, incident date and a clear hint when something is needed. */
export function MyClaimsPage() {
  const { t, c, lang } = useI18n()
  const claims = useClaims({ limit: 100 })
  const items = claims.data?.items ?? []
  const open = items.filter((claim) => !FINAL.has(claim.status) && claim.status !== 'DRAFT')
  const statuses = useClaimStatuses(open.map((claim) => claim.id))
  const statusById = new Map(open.map((claim, index) => [claim.id, statuses[index]?.data]))

  return (
    <PageContainer width="narrow">
      <PageHeader
        title={t('portal.title')}
        subtitle={t('portal.subtitle')}
        actions={
          <ButtonLink to="/my/claims/new" variant="primary" icon={<FilePlus2 className="size-4" aria-hidden="true" />}>
            {t('portal.new')}
          </ButtonLink>
        }
      />
      {claims.isLoading ? (
        <div className="space-y-3">
          <SkeletonCard rows={2} />
          <SkeletonCard rows={2} />
        </div>
      ) : claims.error ? (
        <ErrorState error={claims.error} onRetry={() => claims.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Inbox />}
          title={t('portal.empty')}
          action={
            <ButtonLink to="/my/claims/new" variant="primary" icon={<FilePlus2 className="size-4" aria-hidden="true" />}>
              {t('portal.new')}
            </ButtonLink>
          }
        >
          {t('portal.emptyHint')}
        </EmptyState>
      ) : (
        <ul className="space-y-3">
          {items.map((claim) => {
            const hints = actionHints(claim, statusById.get(claim.id), t)
            const href = claim.status === 'DRAFT' ? `/my/claims/new?claim=${claim.id}&step=3` : `/my/claims/${claim.id}`
            return (
              <li key={claim.id}>
                <Link
                  to={href}
                  aria-label={t('portal.viewClaim', { number: claim.claim_number })}
                  className="group block rounded-lg border border-slate-200 bg-white p-4 shadow-(--shadow-card) transition-colors hover:border-accent-300"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-semibold text-slate-900">{claim.claim_number}</p>
                      <p className="text-sm text-slate-600">{c('claimType', claim.claim_type)}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge kind="claim" value={claim.status} label={claim.status_label} />
                      <ChevronRight className="size-4 text-slate-400 group-hover:text-accent-700" aria-hidden="true" />
                    </div>
                  </div>
                  <p className="mt-2 text-sm text-slate-600">
                    {t('portal.incident', { date: formatDate(claim.incident_date, lang) })}
                    {claim.peril ? ` · ${c('peril', claim.peril)}` : ''}
                  </p>
                  {hints.length ? (
                    <div className="mt-3 rounded-md border border-warn-200 bg-warn-50 px-3 py-2 text-sm text-warn-800">
                      <p className="flex items-center gap-1.5 font-medium">
                        <AlertCircle className="size-4" aria-hidden="true" />
                        {t('portal.action.needed')}
                      </p>
                      <ul className="mt-0.5 list-disc pl-6">
                        {hints.map((hint) => (
                          <li key={hint}>{hint}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </PageContainer>
  )
}
