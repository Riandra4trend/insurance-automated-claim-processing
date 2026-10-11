import { Network } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useQueue } from '../../api/hooks'
import type { ClaimSummary } from '../../api/types'
import { EmptyState, ErrorState } from '../../components/Feedback'
import { PageContainer, PageHeader } from '../../components/Layout'
import { DataTable, type Column } from '../../components/Table'
import { useI18n } from '../../i18n'
import { useClaimColumns } from '../officer/QueuePage'

/** SIU queue: referred claims, investigation recommendations and open flags with score >= 30, by priority. */
export function SiuQueuePage() {
  const { t } = useI18n()
  const queue = useQueue('siu', 'all', { refetchInterval: 30_000 })
  const base = useClaimColumns()
  const graph: Column<ClaimSummary> = {
    key: 'graph',
    header: <span className="sr-only">{t('siuq.graph')}</span>,
    align: 'right',
    cell: (claim) => (
      <Link to={`/graph/${claim.id}`} className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50">
        <Network className="size-3.5" aria-hidden="true" />
        {t('siuq.graph')}
        <span className="sr-only">{claim.claim_number}</span>
      </Link>
    ),
  }
  // Fraud score first after the claim: it is what the SIU team sorts by.
  const columns = [base[0], base.find((c) => c.key === 'fraud')!, ...base.filter((c) => c.key !== 'fraud' && c.key !== 'claim'), graph]
  const rows = [...(queue.data?.items ?? [])].sort((a, b) => (b.fraud_score ?? 0) - (a.fraud_score ?? 0))

  return (
    <PageContainer>
      <PageHeader title={t('siuq.title')} subtitle={t('siuq.subtitle')} />
      {queue.error ? (
        <ErrorState error={queue.error} onRetry={() => queue.refetch()} />
      ) : (
        <DataTable columns={columns} rows={queue.data ? rows : undefined} rowKey={(c) => c.id} loading={queue.isLoading} caption={t('siuq.title')} empty={<EmptyState title={t('siuq.empty')} />} />
      )}
    </PageContainer>
  )
}
