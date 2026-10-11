import { Filter, RotateCcw } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuditLog } from '../../api/hooks'
import { Button } from '../../components/Button'
import { EmptyState, ErrorState } from '../../components/Feedback'
import { TextField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { DataTable } from '../../components/Table'
import { hasCodeLabel, useI18n } from '../../i18n'
import { formatDateTime } from '../../lib/format'
import { summarizeDetails } from '../officer/workbench/TimelineTab'

const PAGE = 50
const COMMON_ACTIONS = [
  'LOGIN',
  'LOGIN_FAILED',
  'VIEW_CLAIM',
  'VIEW_PAGE',
  'VIEW_DOCUMENT',
  'PII_REVEALED',
  'DECISION',
  'DECISION_REVIEWED',
  'FIELD_CORRECT',
  'FIELD_ACCEPT',
  'CLAIM_CREATED',
  'CLAIM_SUBMITTED',
  'STATUS_CHANGED',
  'CONFIG_DRAFTED',
  'CONFIG_PUBLISHED',
  'USER_CREATED',
  'USER_UPDATED',
  'TRAINING_EXPORT',
  'BULK_IMPORT',
]

/** Audit log with claim / action filters and paging. */
export function AuditPage() {
  const { t, c, lang } = useI18n()
  const [claimId, setClaimId] = useState('')
  const [action, setAction] = useState('')
  const [filters, setFilters] = useState<{ claim_id?: string; action?: string }>({})
  const [offset, setOffset] = useState(0)
  const audit = useAuditLog({ ...filters, limit: PAGE, offset })
  const rows = audit.data?.items ?? []

  function apply(event: FormEvent) {
    event.preventDefault()
    setOffset(0)
    setFilters({ claim_id: claimId.trim() || undefined, action: action.trim().toUpperCase() || undefined })
  }

  return (
    <>
      <PageHeader title={t('audit.title')} subtitle={t('audit.subtitle')} />
      <form onSubmit={apply} className="mb-4 flex flex-wrap items-end gap-3">
        <TextField label={t('audit.claimId')} value={claimId} onChange={(e) => setClaimId(e.target.value)} containerClassName="w-80" className="font-mono" spellCheck={false} />
        <div className="w-64">
          <TextField label={t('audit.action')} value={action} onChange={(e) => setAction(e.target.value)} list="audit-actions" hint={t('audit.actionHint')} className="font-mono" spellCheck={false} />
          <datalist id="audit-actions">
            {COMMON_ACTIONS.map((a) => (
              <option key={a} value={a} />
            ))}
          </datalist>
        </div>
        <div className="flex gap-2 pb-5">
          <Button type="submit" variant="primary" icon={<Filter className="size-4" aria-hidden="true" />}>
            {t('audit.apply')}
          </Button>
          <Button
            icon={<RotateCcw className="size-4" aria-hidden="true" />}
            onClick={() => {
              setClaimId('')
              setAction('')
              setFilters({})
              setOffset(0)
            }}
          >
            {t('audit.reset')}
          </Button>
        </div>
      </form>
      {audit.error ? (
        <ErrorState error={audit.error} onRetry={() => audit.refetch()} />
      ) : (
        <div className={audit.isFetching && audit.isPlaceholderData ? 'opacity-60' : ''}>
          <DataTable
            caption={t('audit.title')}
            rows={audit.data?.items}
            loading={audit.isLoading}
            rowKey={(e) => e.id}
            empty={<EmptyState title={t('audit.empty')} />}
            columns={[
              { key: 'at', header: t('col.time'), cell: (e) => <span className="text-xs whitespace-nowrap">{formatDateTime(e.at, lang)}</span> },
              {
                key: 'actor',
                header: t('col.actor'),
                cell: (e) => (
                  <div>
                    <p className="font-medium">{e.actor ?? t('tl.system')}</p>
                    {e.roles?.length ? <p className="text-xs text-slate-500">{e.roles.join(', ')}</p> : null}
                  </div>
                ),
              },
              {
                key: 'action',
                header: t('col.action'),
                cell: (e) => (
                  <div>
                    <p className="text-sm font-medium">{hasCodeLabel('auditAction', e.action) ? c('auditAction', e.action) : e.action}</p>
                    <p className="font-mono text-[11px] text-slate-500">{e.action}</p>
                  </div>
                ),
              },
              {
                key: 'claim',
                header: t('col.claim'),
                cell: (e) =>
                  e.claim_id ? (
                    <Link to={`/work/${e.claim_id}`} className="link font-mono text-xs">
                      {e.claim_id.slice(0, 8)}…
                    </Link>
                  ) : (
                    <span className="text-slate-400">—</span>
                  ),
              },
              { key: 'entity', header: t('col.entity'), cell: (e) => (e.entity_type ? <span className="font-mono text-xs">{`${e.entity_type}${e.entity_id ? `:${e.entity_id.slice(0, 8)}` : ''}`}</span> : '—') },
              { key: 'details', header: t('col.details'), cell: (e) => <span className="block max-w-96 text-xs break-words text-slate-600">{summarizeDetails(e.details) || '—'}</span> },
              { key: 'ip', header: 'IP', cell: (e) => <span className="font-mono text-xs">{e.ip ?? '—'}</span> },
            ]}
          />
          <div className="mt-3 flex items-center justify-between gap-2 text-sm">
            <span className="text-slate-600">{rows.length ? t('common.pageRange', { from: offset + 1, to: offset + rows.length }) : null}</span>
            <div className="flex gap-2">
              <Button size="sm" onClick={() => setOffset((o) => Math.max(0, o - PAGE))} disabled={offset === 0}>
                {t('common.previous')}
              </Button>
              <Button size="sm" onClick={() => setOffset((o) => o + PAGE)} disabled={rows.length < PAGE}>
                {t('common.nextPage')}
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
