import { ArrowLeft, Link2, TriangleAlert } from 'lucide-react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useClaimGraph } from '../../api/hooks'
import { Callout, ErrorState, SkeletonCard } from '../../components/Feedback'
import { LinkGraph } from '../../components/Graph'
import { PageContainer, PageHeader } from '../../components/Layout'
import { useI18n } from '../../i18n'
import { ButtonLink } from '../../components/Button'

/** Link analysis (CL-FR-63): shared people, phones, bank accounts, addresses, workshops and vehicles. */
export function GraphPage() {
  const { claimId } = useParams()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const { t, c } = useI18n()
  const hops = Math.min(3, Math.max(1, Number(params.get('hops') ?? 2) || 2))
  const graph = useClaimGraph(claimId, hops)
  const root = graph.data?.nodes.find((n) => n.root)

  return (
    <PageContainer>
      <PageHeader
        title={`${t('graph.title')}${root ? ` — ${root.label}` : ''}`}
        subtitle={t('graph.subtitle')}
        back={
          claimId ? (
            <ButtonLink to={`/work/${claimId}`} variant="ghost" size="sm" icon={<ArrowLeft className="size-4" aria-hidden="true" />}>
              {t('graph.backToClaim')}
            </ButtonLink>
          ) : null
        }
        actions={
          <div role="group" aria-label={t('graph.hops')} className="inline-flex items-center gap-2">
            <span className="text-sm text-slate-600">{t('graph.hops')}</span>
            <div className="inline-flex overflow-hidden rounded-md border border-slate-300 bg-white">
              {[1, 2, 3].map((h) => (
                <button
                  key={h}
                  type="button"
                  aria-pressed={hops === h}
                  onClick={() => setParams({ hops: String(h) }, { replace: true })}
                  className={`px-3 py-1.5 text-sm font-medium ${hops === h ? 'bg-slate-800 text-white' : 'text-slate-700 hover:bg-slate-100'}`}
                >
                  {h}
                </button>
              ))}
            </div>
          </div>
        }
      />
      {graph.isLoading ? (
        <SkeletonCard rows={12} />
      ) : graph.error || !graph.data ? (
        <ErrorState error={graph.error} onRetry={() => graph.refetch()} />
      ) : (
        <div className={`space-y-4 ${graph.isFetching ? 'opacity-70' : ''}`}>
          {graph.data.linked_claims > 0 ? (
            <Callout tone="warn" title={t('graph.linked', { n: graph.data.linked_claims, claims: graph.data.linked_claim_numbers.join(', ') })} />
          ) : (
            <Callout tone="info">{t('graph.noLinks')}</Callout>
          )}
          {graph.data.truncated ? (
            <Callout tone="warn">
              <span className="flex items-center gap-1.5">
                <TriangleAlert className="size-4" aria-hidden="true" />
                {t('graph.truncated')}
              </span>
            </Callout>
          ) : null}
          <p className="text-xs text-slate-500">{t('graph.hint')}</p>
          <LinkGraph graph={graph.data} onOpenClaim={(id) => navigate(`/work/${id}`)} />
          <details className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
            <summary className="cursor-pointer font-medium text-slate-800">{t('graph.nodeList')}</summary>
            <ul className="mt-2 grid grid-cols-1 gap-1 sm:grid-cols-2">
              {graph.data.nodes.map((node) => {
                const id = node.kind === 'claim' && node.id.startsWith('claim:') ? node.id.slice(6) : null
                return (
                  <li key={node.id} className="flex items-center gap-2">
                    <span className="w-24 shrink-0 text-xs text-slate-500">{c('graphKind', node.kind)}</span>
                    {id && !node.historical && !node.root ? (
                      <button type="button" className="link inline-flex items-center gap-1" onClick={() => navigate(`/work/${id}`)}>
                        <Link2 className="size-3.5" aria-hidden="true" />
                        {node.label}
                      </button>
                    ) : (
                      <span className={node.root ? 'font-semibold' : undefined}>
                        {node.label}
                        {node.historical ? ` (${t('graph.historical')}${node.outcome ? `: ${node.outcome}` : ''})` : ''}
                      </span>
                    )}
                  </li>
                )
              })}
            </ul>
          </details>
        </div>
      )}
    </PageContainer>
  )
}
