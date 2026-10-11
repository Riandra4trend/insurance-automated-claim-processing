import { useQueue } from '../../api/hooks'
import { EmptyState, ErrorState } from '../../components/Feedback'
import { PageContainer, PageHeader } from '../../components/Layout'
import { DataTable } from '../../components/Table'
import { useI18n } from '../../i18n'
import { useClaimColumns } from '../officer/QueuePage'

/** Randomly sampled final decisions for QA review (guards against rubber-stamping). */
export function AuditSamplePage() {
  const { t } = useI18n()
  const queue = useQueue('audit-sample', 'all', { refetchInterval: 60_000 })
  const columns = useClaimColumns()
  return (
    <PageContainer>
      <PageHeader title={t('as.title')} subtitle={t('as.subtitle')} />
      {queue.error ? (
        <ErrorState error={queue.error} onRetry={() => queue.refetch()} />
      ) : (
        <DataTable columns={columns} rows={queue.data?.items} rowKey={(c) => c.id} loading={queue.isLoading} caption={t('as.title')} empty={<EmptyState title={t('as.empty')} />} />
      )}
    </PageContainer>
  )
}
