import { Pencil } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useConfigs } from '../../api/hooks'
import { useAuth } from '../../auth/AuthContext'
import { Badge } from '../../components/Badge'
import { EmptyState, ErrorState } from '../../components/Feedback'
import { PageHeader } from '../../components/Layout'
import { DataTable } from '../../components/Table'
import { useI18n } from '../../i18n'

export const SIU_EDITABLE_RULES = ['red_flags', 'integrity']

export function canEditRule(roles: string[], key: string): boolean {
  return roles.includes('admin') || (roles.includes('siu') && SIU_EDITABLE_RULES.includes(key))
}

/** RULE keys with published / latest version and description. */
export function RulesListPage() {
  const { t, c } = useI18n()
  const { user } = useAuth()
  const configs = useConfigs('RULE')
  const isSiuOnly = !!user && user.roles.includes('siu') && !user.roles.includes('admin')

  return (
    <>
      <PageHeader title={t('rules.title')} subtitle={t('rules.subtitle')} />
      {isSiuOnly ? <p className="mb-3 text-sm text-slate-600">{t('rules.siuNote')}</p> : null}
      {configs.error ? (
        <ErrorState error={configs.error} onRetry={() => configs.refetch()} />
      ) : (
        <DataTable
          caption={t('rules.title')}
          rows={configs.data?.items}
          loading={configs.isLoading}
          rowKey={(r) => r.key}
          empty={<EmptyState title={t('re.noVersions')} />}
          columns={[
            {
              key: 'key',
              header: t('rules.col.key'),
              cell: (r) => (
                <Link to={`/admin/rules/${r.key}`} className="link font-mono font-semibold">
                  {r.key}
                </Link>
              ),
            },
            { key: 'description', header: t('common.description'), cell: (r) => <span className="text-sm text-slate-700">{r.description ?? '—'}</span> },
            {
              key: 'published',
              header: t('rules.col.published'),
              cell: (r) => (r.published_version ? <Badge tone="pass">v{r.published_version}</Badge> : <span className="text-slate-400">—</span>),
            },
            {
              key: 'latest',
              header: t('rules.col.latest'),
              cell: (r) => (
                <span className="flex items-center gap-1.5">
                  v{r.latest_version}
                  {r.published_version !== r.latest_version ? <Badge tone="warn">{c('configStatus', 'DRAFT')}</Badge> : null}
                </span>
              ),
            },
            {
              key: 'edit',
              header: <span className="sr-only">{t('common.actions')}</span>,
              align: 'right',
              cell: (r) => (
                <Link to={`/admin/rules/${r.key}`} className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50">
                  <Pencil className="size-3.5" aria-hidden="true" />
                  {t('rules.open')}
                  {!canEditRule(user?.roles ?? [], r.key) ? <span className="text-slate-400">({t('rules.readOnly')})</span> : null}
                </Link>
              ),
            },
          ]}
        />
      )}
    </>
  )
}
