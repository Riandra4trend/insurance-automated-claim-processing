import { RefreshCw, Search, UserPlus, X } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useClaims, useQueue } from '../../api/hooks'
import type { ClaimSummary, QueueScope } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { ButtonLink, IconButton } from '../../components/Button'
import { EmptyState, ErrorState } from '../../components/Feedback'
import { FraudScore } from '../../components/FraudScore'
import { PageContainer, PageHeader } from '../../components/Layout'
import { MoneyRange } from '../../components/MoneyRange'
import { SlaChip } from '../../components/SlaChip'
import { StatusBadge } from '../../components/StatusBadge'
import { DataTable, type Column } from '../../components/Table'
import { Tabs } from '../../components/Tabs'
import { useI18n } from '../../i18n'
import { formatConfidence, formatDate, formatTime } from '../../lib/format'
import { useDebouncedValue } from '../../lib/hooks'

/** Columns shared by the staff claim tables (officer queue, SIU queue, audit sample, search). */
export function useClaimColumns(options: { showAssignee?: boolean; linkTo?: (claim: ClaimSummary) => string } = {}): Column<ClaimSummary>[] {
  const { t, c, lang } = useI18n()
  const linkTo = options.linkTo ?? ((claim: ClaimSummary) => `/work/${claim.id}`)
  const columns: Column<ClaimSummary>[] = [
    {
      key: 'claim',
      header: t('col.claim'),
      cell: (claim) => (
        <div className="min-w-36">
          <Link to={linkTo(claim)} className="link font-semibold">
            {claim.claim_number}
          </Link>
          <p className="text-xs text-slate-500">
            {claim.policy_number ?? '—'} · {formatDate(claim.incident_date, lang)}
          </p>
        </div>
      ),
    },
    { key: 'type', header: t('col.type'), cell: (claim) => <span className="text-sm">{c('claimType', claim.claim_type)}</span> },
    {
      key: 'recommendation',
      header: t('col.recommendation'),
      cell: (claim) =>
        claim.recommendation_status ? (
          <div className="flex flex-col items-start gap-0.5">
            <StatusBadge kind="recommendation" value={claim.recommendation_status} label={claim.recommendation_title} />
            <span className="text-xs text-slate-500 tabular">
              {t('rec.confidence')} {formatConfidence(claim.recommendation_confidence)}
            </span>
          </div>
        ) : (
          <span className="text-slate-400">—</span>
        ),
    },
    { key: 'net', header: t('col.netPayable'), align: 'right', cell: (claim) => <MoneyRange low={claim.net_payable_low} high={claim.net_payable_high} /> },
    { key: 'fraud', header: t('col.fraud'), cell: (claim) => <FraudScore score={claim.fraud_score} compact /> },
    { key: 'sla', header: t('col.sla'), cell: (claim) => <SlaChip dueAt={claim.sla_due_at} paused={claim.sla_paused} breached={claim.sla_breached} status={claim.status} /> },
    { key: 'status', header: t('col.status'), cell: (claim) => <StatusBadge kind="claim" value={claim.status} label={claim.status_label} /> },
  ]
  if (options.showAssignee !== false) {
    columns.push({
      key: 'assignee',
      header: t('col.assignee'),
      cell: (claim) => (claim.assigned_to ? <span className="text-sm">{claim.assigned_to}</span> : <span className="text-sm text-slate-400 italic">{t('unassigned')}</span>),
    })
  }
  return columns
}

const SCOPES: QueueScope[] = ['mine', 'unassigned', 'all']

/** Officer work queue (CL-FR-82): my / unassigned / all open claims ordered by SLA and priority; search by q. */
export function QueuePage() {
  const { t, lang } = useI18n()
  const { hasRole } = useAuth()
  const [params, setParams] = useSearchParams()
  const scopeParam = params.get('scope') as QueueScope | null
  const scope: QueueScope = scopeParam && SCOPES.includes(scopeParam) ? scopeParam : hasRole('officer') ? 'mine' : 'all'
  const [query, setQuery] = useState(params.get('q') ?? '')
  const debounced = useDebouncedValue(query.trim(), 300)
  const searching = debounced.length >= 2
  const queue = useQueue('officer', scope, { refetchInterval: 30_000, enabled: !searching })
  const search = useClaims({ q: debounced, limit: 50 }, { enabled: searching })
  const columns = useClaimColumns()
  const active = searching ? search : queue

  return (
    <PageContainer>
      <PageHeader
        title={t('queue.title')}
        subtitle={t('queue.subtitle')}
        actions={
          <ButtonLink to="/intake" variant="primary" icon={<UserPlus className="size-4" aria-hidden="true" />}>
            {t('queue.newClaim')}
          </ButtonLink>
        }
      />
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div role="search" className="relative w-full max-w-md">
          <label htmlFor="queue-search" className="sr-only">
            {t('queue.searchLabel')}
          </label>
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
          <input
            id="queue-search"
            type="search"
            className="form-input pr-9 pl-9"
            placeholder={t('queue.searchPlaceholder')}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              const next = new URLSearchParams(params)
              if (e.target.value.trim()) next.set('q', e.target.value)
              else next.delete('q')
              setParams(next, { replace: true })
            }}
          />
          {query ? (
            <button
              type="button"
              className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-slate-500 hover:bg-slate-100"
              onClick={() => {
                setQuery('')
                const next = new URLSearchParams(params)
                next.delete('q')
                setParams(next, { replace: true })
              }}
              aria-label={t('queue.clearSearch')}
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          ) : null}
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <span>{active.dataUpdatedAt ? t('common.updatedAt', { time: formatTime(new Date(active.dataUpdatedAt).toISOString(), lang) }) : null}</span>
          <span className="hidden sm:inline">· {t('queue.autoRefresh')}</span>
          <IconButton label={t('common.refresh')} icon={<RefreshCw className={`size-4 ${active.isFetching ? 'animate-spin' : ''}`} aria-hidden="true" />} onClick={() => active.refetch()} />
        </div>
      </div>

      {searching ? (
        <h2 className="mb-2 text-sm font-semibold text-slate-800">{t('queue.searchResults', { q: debounced })}</h2>
      ) : (
        <Tabs
          idPrefix="queue"
          label={t('queue.title')}
          className="mb-4"
          value={scope}
          onChange={(next) => {
            const p = new URLSearchParams(params)
            p.set('scope', next)
            setParams(p, { replace: true })
          }}
          items={[
            { id: 'mine', label: t('queue.tab.mine') },
            { id: 'unassigned', label: t('queue.tab.unassigned') },
            { id: 'all', label: t('queue.tab.all') },
          ]}
        />
      )}

      <div role={searching ? undefined : 'tabpanel'} id={searching ? undefined : `queue-panel-${scope}`} aria-labelledby={searching ? undefined : `queue-tab-${scope}`}>
        {active.error ? (
          <ErrorState error={active.error} onRetry={() => active.refetch()} />
        ) : (
          <DataTable
            columns={columns}
            rows={active.data?.items}
            rowKey={(claim) => claim.id}
            loading={active.isLoading}
            caption={t('queue.title')}
            rowClassName={(claim) => (claim.sla_breached ? 'bg-fail-50/40' : '')}
            empty={<EmptyState title={searching ? t('queue.noResults') : t('queue.empty')} />}
          />
        )}
      </div>
    </PageContainer>
  )
}
