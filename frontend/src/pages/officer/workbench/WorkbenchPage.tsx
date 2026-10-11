import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ClipboardCheck, Gavel, Loader2, MessageSquareMore, RefreshCcw, ShieldAlert, TriangleAlert, UserCheck } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { qk, useAssignClaim, useClaimDetail, useClaimStatus, useMeta, useOpenClaim, useReclassifyPage, useRerun } from '../../../api/hooks'
import type { BBox, ClaimDetail, DecisionType, EvidenceItem, ExtractedField } from '../../../api/types'
import { useAuth } from '../../../auth/AuthContext'
import { Badge } from '../../../components/Badge'
import { Button } from '../../../components/Button'
import { EvidenceViewer, type Highlight } from '../../../components/EvidenceViewer'
import { Callout, ErrorState, SkeletonCard } from '../../../components/Feedback'
import { PageContainer } from '../../../components/Layout'
import { SlaChip } from '../../../components/SlaChip'
import { StatusBadge } from '../../../components/StatusBadge'
import { TabPanel, Tabs } from '../../../components/Tabs'
import { useToast } from '../../../components/Toast'
import { useI18n } from '../../../i18n'
import { useDocumentTitle } from '../../../lib/hooks'
import { ChecksTab } from './ChecksTab'
import { DECIDABLE, FINAL, WorkbenchContext, type WorkbenchApi } from './context'
import { DamageTab } from './DamageTab'
import { DecisionDialog } from './DecisionDialog'
import { ExtractedDataTab, fieldLabel } from './ExtractedDataTab'
import { FlagsTab } from './FlagsTab'
import { MessagesTab } from './MessagesTab'
import { PolicyTab } from './PolicyTab'
import { RecommendationTab } from './RecommendationTab'
import { SurveyDialog } from './SurveyDialog'
import { TimelineTab } from './TimelineTab'

type TabId = 'recommendation' | 'extracted' | 'checks' | 'damage' | 'flags' | 'policy' | 'timeline' | 'messages'

/**
 * Review workbench (CL-FR-80/81). Deciders "open" the claim on mount (TRIAGED -> IN_REVIEW, assignment);
 * other staff read it. While the pipeline runs we poll the cheap status endpoint every 4 s and refetch the
 * (audited) detail once processing has finished.
 */
export function WorkbenchPage() {
  const { claimId } = useParams()
  const { hasRole } = useAuth()
  const isDecider = hasRole('officer', 'supervisor', 'committee')
  const openClaim = useOpenClaim()
  const [opened, setOpened] = useState(!isDecider)
  const openedFor = useRef<string | null>(null)

  useEffect(() => {
    if (!claimId || !isDecider || openedFor.current === claimId) return
    openedFor.current = claimId
    setOpened(false)
    openClaim.mutate(claimId, { onSettled: () => setOpened(true) })
    // open once per claim (openClaim is a stable mutation object)
  }, [claimId, isDecider])

  const detail = useClaimDetail(claimId, { enabled: opened })

  if (!opened || detail.isLoading) {
    return (
      <PageContainer width="full">
        <SkeletonCard rows={2} />
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
          <SkeletonCard rows={10} />
          <SkeletonCard rows={10} />
        </div>
      </PageContainer>
    )
  }
  if (detail.error || !detail.data) {
    return (
      <PageContainer width="full">
        <ErrorState error={detail.error} onRetry={() => detail.refetch()} />
      </PageContainer>
    )
  }
  return <Workbench claim={detail.data} detailUpdatedAt={detail.dataUpdatedAt} />
}

function Workbench({ claim, detailUpdatedAt }: { claim: ClaimDetail; detailUpdatedAt: number }) {
  const { t, c, L } = useI18n()
  const { user, hasRole } = useAuth()
  const toast = useToast()
  const client = useQueryClient()
  const meta = useMeta()
  const reclassify = useReclassifyPage(claim.id)
  const rerun = useRerun(claim.id)
  const assign = useAssignClaim(claim.id)
  const [tab, setTab] = useState<TabId>('recommendation')
  const [selectedPageId, setSelectedPageId] = useState<string | null>(null)
  const [highlights, setHighlights] = useState<Highlight[]>([])
  const [highlightLabel, setHighlightLabel] = useState<string | null>(null)
  const [decision, setDecision] = useState<DecisionType | null>(null)
  const [surveyOpen, setSurveyOpen] = useState(false)
  const lastImageRefresh = useRef(0)
  useDocumentTitle(claim.claim_number, t('app.name'))

  const canDecide = hasRole('officer', 'supervisor', 'committee')
  const canReview = hasRole('officer', 'supervisor', 'committee', 'siu', 'admin')
  const canEditDamage = hasRole('officer', 'supervisor', 'surveyor')
  const closed = FINAL.has(claim.status)
  const pendingDecision = claim.decisions.find((d) => d.status === 'PENDING_APPROVAL')
  const decidable = canDecide && DECIDABLE.has(claim.status) && !pendingDecision
  const processing = claim.pipeline_status === 'QUEUED' || claim.pipeline_status === 'RUNNING'

  // Poll the lightweight status view while the pipeline runs; refetch the (audited) detail once it is done.
  // Only the detail is invalidated, once per status sample: invalidating the status query as well would
  // re-trigger this effect and keep cancelling the detail refetch.
  const poll = useClaimStatus(claim.id, { enabled: processing, pollMs: 4000 })
  const handledSample = useRef(0)
  useEffect(() => {
    if (!processing || !poll.data || poll.data.processing) return
    if (poll.dataUpdatedAt <= detailUpdatedAt || handledSample.current === poll.dataUpdatedAt) return
    handledSample.current = poll.dataUpdatedAt
    void client.invalidateQueries({ queryKey: qk.claim(claim.id) })
    void client.invalidateQueries({ queryKey: qk.timeline(claim.id) })
    void client.invalidateQueries({ queryKey: ['queue'] })
  }, [processing, poll.data, poll.dataUpdatedAt, detailUpdatedAt, client, claim.id])

  const refreshDetail = useCallback(() => client.invalidateQueries({ queryKey: qk.claim(claim.id) }), [client, claim.id])

  const onImageLoad = useCallback(() => {
    // The page view was audited server-side; the recommendation is revealed once evidence has been opened.
    if (claim.recommendation?.hidden) void refreshDetail()
  }, [claim.recommendation, refreshDetail])

  const onImageError = useCallback(() => {
    // Signed media URLs are short-lived: fetch fresh ones (at most every 15 s).
    if (Date.now() - lastImageRefresh.current < 15_000) return
    lastImageRefresh.current = Date.now()
    void refreshDetail()
  }, [refreshDetail])

  const pageIds = useMemo(() => new Set(claim.pages.map((p) => p.id)), [claim.pages])

  const focusBox = useCallback(
    (pageId: string, bbox: BBox | null, label: string) => {
      if (!pageIds.has(pageId)) {
        toast.info(t('ev.noEvidence'))
        return
      }
      setSelectedPageId(pageId)
      setHighlights([{ pageId, bbox, label }])
      setHighlightLabel(label)
    },
    [pageIds, toast, t],
  )

  const focusField = useCallback(
    (field: ExtractedField) => {
      if (!field.page_id) return
      focusBox(field.page_id, field.bbox, `${fieldLabel(field, L, c)}: ${String(field.value ?? '—')}`)
    },
    [focusBox, L, c],
  )

  const showEvidence = useCallback(
    (items: EvidenceItem[], label: string) => {
      const list: Highlight[] = []
      for (const item of items) {
        let pageId = item.page_id ?? null
        if (pageId && !pageIds.has(pageId)) pageId = null
        if (!pageId && item.document_id) pageId = claim.documents.find((d) => d.id === item.document_id)?.page_ids[0] ?? null
        if (!pageId && item.field_id) pageId = claim.documents.flatMap((d) => d.fields).find((f) => f.id === item.field_id)?.page_id ?? null
        if (!pageId) continue
        const suffix = item.line ? ` · ${t('ext.col.line')} ${item.line}` : item.other_claim ? ` · ${t('ev.matchesClaim', { claim: item.other_claim })}` : ''
        list.push({ pageId, bbox: item.bbox ?? null, label: `${label}${suffix}` })
      }
      if (!list.length) {
        toast.info(t('ev.noEvidence'))
        return
      }
      setSelectedPageId(list[0].pageId)
      setHighlights(list)
      setHighlightLabel(label)
    },
    [claim.documents, pageIds, toast, t],
  )

  const api = useMemo<WorkbenchApi | null>(
    () => (user ? { claim, meta: meta.data, user, canDecide, canReview, canEditDamage, closed, focusField, focusBox, showEvidence } : null),
    [claim, meta.data, user, canDecide, canReview, canEditDamage, closed, focusField, focusBox, showEvidence],
  )
  if (!api) return null

  const failCount = claim.checks.filter((x) => x.status === 'FAIL').length
  const openFlags = claim.flags.filter((f) => f.status === 'OPEN').length
  const draftCount = claim.messages.filter((m) => m.status === 'DRAFT').length
  const counter = (n: number, tone: 'fail' | 'warn' | 'neutral') =>
    n ? (
      <Badge tone={tone} className="px-1.5 py-0">
        {n}
      </Badge>
    ) : undefined

  const tabs = [
    { id: 'recommendation' as const, label: t('tab.recommendation') },
    { id: 'extracted' as const, label: t('tab.extracted') },
    { id: 'checks' as const, label: t('tab.checks'), badge: counter(failCount, 'fail') },
    { id: 'damage' as const, label: t('tab.damage') },
    { id: 'flags' as const, label: t('tab.flags'), badge: counter(openFlags, 'warn') },
    { id: 'policy' as const, label: t('tab.policy') },
    { id: 'timeline' as const, label: t('tab.timeline') },
    { id: 'messages' as const, label: t('tab.messages'), badge: counter(draftCount, 'warn') },
  ]

  async function doRerun() {
    try {
      await rerun.mutateAsync()
      toast.success(t('wb.rerunQueued'))
    } catch (error) {
      toast.error(error)
    }
  }

  async function assignToMe() {
    try {
      await assign.mutateAsync(null)
      toast.success(t('wb.assigned'))
    } catch (error) {
      toast.error(error)
    }
  }

  return (
    <WorkbenchContext.Provider value={api}>
      <PageContainer width="full" className="space-y-4">
        {/* header */}
        <header className="card p-4">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0 space-y-1.5">
              <Link to="/queue" className="link inline-flex items-center gap-1 text-xs">
                <ArrowLeft className="size-3.5" aria-hidden="true" />
                {t('queue.title')}
              </Link>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-semibold text-slate-900">{claim.claim_number}</h1>
                <StatusBadge kind="claim" value={claim.status} label={claim.status_label} />
                {claim.data_class !== 'REAL' ? <Badge tone="info">{c('dataClass', claim.data_class)}</Badge> : null}
                {claim.audit_sample ? <Badge tone="accent">{t('wb.auditSample')}</Badge> : null}
              </div>
              <dl className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-600">
                <div className="flex gap-1">
                  <dt className="sr-only">{t('claim.type')}</dt>
                  <dd>{c('claimType', claim.claim_type)}</dd>
                </div>
                <div className="flex gap-1">
                  <dt>{t('wb.policy')}:</dt>
                  <dd className="font-medium text-slate-800">{claim.policy_number ?? '—'}</dd>
                </div>
                <div className="flex items-center gap-1">
                  <dt>{t('col.sla')}:</dt>
                  <dd>
                    <SlaChip dueAt={claim.sla_due_at} paused={claim.sla_paused} breached={claim.sla_breached} status={claim.status} />
                  </dd>
                </div>
                <div className="flex gap-1">
                  <dt>{t('wb.assignee')}:</dt>
                  <dd className="font-medium text-slate-800">{claim.assigned_to ?? <span className="font-normal text-slate-400 italic">{t('unassigned')}</span>}</dd>
                </div>
              </dl>
            </div>
            <div role="group" aria-label={t('wb.actions')} className="flex flex-wrap items-center gap-2">
              {decidable ? (
                <>
                  <Button variant="primary" icon={<Gavel className="size-4" aria-hidden="true" />} onClick={() => setDecision('APPROVE')}>
                    {t('wb.action.decide')}
                  </Button>
                  <Button icon={<MessageSquareMore className="size-4" aria-hidden="true" />} onClick={() => setDecision('REQUEST_INFO')}>
                    {t('wb.action.requestInfo')}
                  </Button>
                  <Button icon={<ShieldAlert className="size-4" aria-hidden="true" />} onClick={() => setDecision('REFER_TO_INVESTIGATION')}>
                    {t('wb.action.refer')}
                  </Button>
                  <Button icon={<TriangleAlert className="size-4" aria-hidden="true" />} onClick={() => setDecision('ESCALATE')}>
                    {t('wb.action.escalate')}
                  </Button>
                </>
              ) : null}
              {canDecide && !closed ? (
                <Button icon={<ClipboardCheck className="size-4" aria-hidden="true" />} onClick={() => setSurveyOpen(true)}>
                  {t('wb.action.assignSurveyor')}
                </Button>
              ) : null}
              {canDecide && !closed && claim.assigned_to_user_id !== api.user.id ? (
                <Button icon={<UserCheck className="size-4" aria-hidden="true" />} onClick={assignToMe} loading={assign.isPending}>
                  {t('wb.action.assignMe')}
                </Button>
              ) : null}
              {hasRole('officer', 'supervisor', 'admin') && !closed ? (
                <Button icon={<RefreshCcw className="size-4" aria-hidden="true" />} onClick={doRerun} loading={rerun.isPending} disabled={processing}>
                  {t('wb.action.rerun')}
                </Button>
              ) : null}
            </div>
          </div>
          <div className="mt-3 space-y-2">
            {processing ? (
              <Callout tone="info" role="status">
                <span className="flex items-center gap-2">
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  {t('wb.processing')}
                </span>
              </Callout>
            ) : null}
            {claim.pipeline_status === 'FAILED' ? (
              <Callout tone="fail" role="alert" title={t('wb.pipelineFailed')}>
                {claim.pipeline_error ? <pre className="mt-1 max-h-32 overflow-auto text-xs whitespace-pre-wrap">{claim.pipeline_error}</pre> : null}
              </Callout>
            ) : null}
            {pendingDecision ? (
              <Callout tone="warn" title={t('wb.pendingDecision', { type: c('decisionType', pendingDecision.decision_type), role: c('role', pendingDecision.required_approval_role) })}>
                {L(pendingDecision.reason_label, pendingDecision.reason_code)}
                {pendingDecision.decided_by ? ` · ${pendingDecision.decided_by}` : ''}
              </Callout>
            ) : null}
            {closed ? <Callout tone="info">{t('wb.closed', { status: L(claim.status_label, claim.status) })}</Callout> : null}
          </div>
        </header>

        {/* split view */}
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
          <section aria-label={t('wb.evidence')} className="min-w-0 xl:sticky xl:top-16 xl:max-h-[calc(100dvh-5rem)] xl:self-start xl:overflow-y-auto">
            <EvidenceViewer
              pages={claim.pages}
              documents={claim.documents}
              files={claim.files}
              findings={claim.damage_findings}
              selectedPageId={selectedPageId}
              onSelectPage={(id) => {
                setSelectedPageId(id)
              }}
              highlights={highlights}
              highlightLabel={highlightLabel}
              onClearHighlights={() => {
                setHighlights([])
                setHighlightLabel(null)
              }}
              docTypeLabels={meta.data?.doc_types ?? {}}
              canReclassify={canReview && !closed}
              reclassifying={reclassify.isPending}
              onReclassify={async (pageId, docType) => {
                try {
                  await reclassify.mutateAsync({ pageId, docType })
                  toast.success(t('ev.reclassified'))
                } catch (error) {
                  toast.error(error)
                }
              }}
              onImageLoad={onImageLoad}
              onImageError={onImageError}
            />
          </section>

          <section aria-label={t('wb.review')} className="min-w-0">
            <div className="card">
              <Tabs idPrefix="wb" label={t('wb.review')} items={tabs} value={tab} onChange={setTab} className="px-2" size="sm" wrap />
              <div className="p-4">
                <TabPanel idPrefix="wb" id="recommendation" active={tab === 'recommendation'}>
                  <RecommendationTab />
                </TabPanel>
                <TabPanel idPrefix="wb" id="extracted" active={tab === 'extracted'}>
                  <ExtractedDataTab />
                </TabPanel>
                <TabPanel idPrefix="wb" id="checks" active={tab === 'checks'}>
                  <ChecksTab />
                </TabPanel>
                <TabPanel idPrefix="wb" id="damage" active={tab === 'damage'}>
                  <DamageTab />
                </TabPanel>
                <TabPanel idPrefix="wb" id="flags" active={tab === 'flags'}>
                  <FlagsTab />
                </TabPanel>
                <TabPanel idPrefix="wb" id="policy" active={tab === 'policy'}>
                  <PolicyTab />
                </TabPanel>
                <TabPanel idPrefix="wb" id="timeline" active={tab === 'timeline'}>
                  <TimelineTab />
                </TabPanel>
                <TabPanel idPrefix="wb" id="messages" active={tab === 'messages'}>
                  <MessagesTab />
                </TabPanel>
              </div>
            </div>
          </section>
        </div>
      </PageContainer>
      <DecisionDialog open={decision !== null} onClose={() => setDecision(null)} initialType={decision ?? 'APPROVE'} />
      <SurveyDialog open={surveyOpen} onClose={() => setSurveyOpen(false)} />
    </WorkbenchContext.Provider>
  )
}

