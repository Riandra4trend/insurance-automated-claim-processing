import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { api, apiBlob, type QueryParams } from './client'
import type {
  AdminUser,
  ApprovalItem,
  AuditLogItem,
  AuthoritySettings,
  BulkImportResult,
  ClaimDetail,
  ClaimGraph,
  ClaimInput,
  ClaimPatch,
  ClaimSummary,
  ConfigKeyInfo,
  ConfigKind,
  ConfigVersion,
  CustomerStatus,
  DamageFinding,
  DamageInput,
  DamagePatch,
  DashboardMetrics,
  Decision,
  DecisionInput,
  DecisionResponse,
  EvaluateResponse,
  ExtractedField,
  JdmGraph,
  LaborRate,
  ListResponse,
  MessageDraftResponse,
  MessageKind,
  Meta,
  PageDetail,
  PageView,
  Party,
  PriceGap,
  PriceImportResult,
  PriceItem,
  PriceItemInput,
  QueueName,
  QueueScope,
  RegisterRequest,
  LoginResponse,
  SiuStatus,
  SurveyCreateResponse,
  SurveyListItem,
  TestReport,
  Timeline,
  UploadResponse,
  User,
  UserCreateInput,
  UserPatchInput,
  WebhookDelivery,
  WebhookInput,
  WebhookList,
  Bi,
  SurveyorOption,
} from './types'

// ------------------------------------------------------------------------------------------ query keys

export const qk = {
  meta: ['meta'] as const,
  claims: (params: QueryParams) => ['claims', params] as const,
  claim: (id: string) => ['claim', id] as const,
  claimStatus: (id: string) => ['claimStatus', id] as const,
  page: (id: string) => ['page', id] as const,
  queue: (name: QueueName, scope: QueueScope) => ['queue', name, scope] as const,
  timeline: (id: string) => ['timeline', id] as const,
  graph: (id: string, hops: number) => ['graph', id, hops] as const,
  surveys: ['surveys'] as const,
  dashboard: (days: number) => ['dashboard', days] as const,
  configs: (kind: ConfigKind) => ['configs', kind] as const,
  configVersions: (kind: ConfigKind, key: string) => ['configVersions', kind, key] as const,
  configVersion: (kind: ConfigKind, key: string, version: number) => ['configVersion', kind, key, version] as const,
  authority: ['authoritySettings'] as const,
  users: (role?: string) => ['users', role ?? 'all'] as const,
  priceList: (filters: QueryParams) => ['priceList', filters] as const,
  laborRates: ['laborRates'] as const,
  priceGaps: (includeResolved: boolean) => ['priceGaps', includeResolved] as const,
  webhooks: ['webhooks'] as const,
  deliveries: ['webhookDeliveries'] as const,
  audit: (filters: QueryParams) => ['audit', filters] as const,
}

/** After anything that changes a claim: its detail, status view, lists and queues. */
export function invalidateClaim(client: QueryClient, claimId: string): Promise<unknown> {
  return Promise.all([
    client.invalidateQueries({ queryKey: qk.claim(claimId) }),
    client.invalidateQueries({ queryKey: qk.claimStatus(claimId) }),
    client.invalidateQueries({ queryKey: ['claims'] }),
    client.invalidateQueries({ queryKey: ['queue'] }),
    client.invalidateQueries({ queryKey: qk.timeline(claimId) }),
  ])
}

// ------------------------------------------------------------------------------------------ meta & auth

export function useMeta() {
  return useQuery({ queryKey: qk.meta, queryFn: () => api.get<Meta>('/meta'), staleTime: 60 * 60 * 1000 })
}

export function useRegister() {
  return useMutation({ mutationFn: (body: RegisterRequest) => api.post<LoginResponse>('/auth/register', body, { anonymous: true, skipAuthRedirect: true }) })
}

// ------------------------------------------------------------------------------------------ claims

export interface ClaimListParams {
  q?: string
  status?: string
  limit?: number
  offset?: number
}

export function useClaims(params: ClaimListParams, options: { enabled?: boolean; refetchInterval?: number | false } = {}) {
  const query: QueryParams = { q: params.q, status: params.status, limit: params.limit ?? 50, offset: params.offset ?? 0 }
  return useQuery({
    queryKey: qk.claims(query),
    queryFn: () => api.get<ListResponse<ClaimSummary>>('/claims', query),
    enabled: options.enabled ?? true,
    refetchInterval: options.refetchInterval,
    placeholderData: keepPreviousData,
  })
}

/** Staff view of a claim (GET /claims/{id}). Every call is audited as VIEW_CLAIM, so avoid polling it. */
export function useClaimDetail(claimId: string | undefined, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: qk.claim(claimId ?? ''),
    queryFn: () => api.get<ClaimDetail>(`/claims/${claimId}`),
    enabled: !!claimId && (options.enabled ?? true),
    staleTime: 30_000,
  })
}

/** Customer-facing status (also used by staff for the cheap "still processing?" poll). */
export function useClaimStatus(claimId: string | undefined, options: { enabled?: boolean; pollMs?: number | ((data?: CustomerStatus) => number | false) } = {}) {
  const poll = options.pollMs
  return useQuery({
    queryKey: qk.claimStatus(claimId ?? ''),
    queryFn: () => api.get<CustomerStatus>(`/claims/${claimId}/status`),
    enabled: !!claimId && (options.enabled ?? true),
    refetchInterval: typeof poll === 'function' ? (query) => poll(query.state.data) : poll,
  })
}

/** Status views for several claims at once (portal list "action needed" hints). */
export function useClaimStatuses(claimIds: string[]) {
  return useQueries({
    queries: claimIds.map((id) => ({
      queryKey: qk.claimStatus(id),
      queryFn: () => api.get<CustomerStatus>(`/claims/${id}/status`),
      staleTime: 30_000,
    })),
  })
}

export function useOpenClaim() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (claimId: string) => api.post<ClaimDetail>(`/claims/${claimId}/open`),
    onSuccess: (detail) => {
      client.setQueryData(qk.claim(detail.id), detail)
      void client.invalidateQueries({ queryKey: ['queue'] })
    },
  })
}

export function useCreateClaim() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: ClaimInput) => api.post<CustomerStatus | ClaimDetail>('/claims', body),
    onSuccess: () => client.invalidateQueries({ queryKey: ['claims'] }),
  })
}

export function usePatchClaim(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: ClaimPatch) => api.patch<CustomerStatus | ClaimDetail>(`/claims/${claimId}`, body),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useSubmitClaim(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<CustomerStatus>(`/claims/${claimId}/submit`),
    onSuccess: (status) => {
      client.setQueryData(qk.claimStatus(claimId), status)
      return invalidateClaim(client, claimId)
    },
  })
}

export function useWithdrawClaim(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (reason: string | null) => api.post<CustomerStatus>(`/claims/${claimId}/withdraw`, { reason: reason || null }),
    onSuccess: (status) => {
      client.setQueryData(qk.claimStatus(claimId), status)
      return invalidateClaim(client, claimId)
    },
  })
}

export interface UploadInput {
  files: File[]
  declaredType?: string | null
  declaredSlot?: string | null
  replacesFileId?: string | null
}

export function useUploadFiles(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ files, declaredType, declaredSlot, replacesFileId }: UploadInput) => {
      const form = new FormData()
      for (const file of files) form.append('files', file, file.name)
      if (declaredType) form.append('declared_type', declaredType)
      if (declaredSlot) form.append('declared_slot', declaredSlot)
      if (replacesFileId) form.append('replaces_file_id', replacesFileId)
      return api.upload<UploadResponse>(`/claims/${claimId}/files`, form)
    },
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useDeleteFile(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (fileId: string) => api.del(`/claims/${claimId}/files/${fileId}`),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useDismissRetake(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ fileId, note }: { fileId: string; note?: string }) =>
      api.post<{ ok: boolean }>(`/claims/${claimId}/files/${fileId}/dismiss-retake`, undefined, { query: { note } }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

// ------------------------------------------------------------------------------------------ review workbench

export function usePageDetail(pageId: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: qk.page(pageId ?? ''),
    queryFn: () => api.get<PageDetail>(`/pages/${pageId}`),
    enabled: !!pageId && enabled,
    staleTime: 5 * 60 * 1000,
  })
}

export function useReviewField(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ fieldId, action, value, note }: { fieldId: string; action: 'accept' | 'correct'; value?: unknown; note?: string }) =>
      api.patch<ExtractedField>(`/fields/${fieldId}`, { action, value, note: note || null }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useReclassifyPage(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ pageId, docType }: { pageId: string; docType: string }) => api.post<PageView>(`/pages/${pageId}/classification`, { doc_type: docType }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useRevealPii(claimId: string) {
  return useMutation({ mutationFn: () => api.get<Party | null>(`/claims/${claimId}/pii`) })
}

export function useAddDamage(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: DamageInput) => api.post<DamageFinding>(`/claims/${claimId}/damage`, body),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function usePatchDamage(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ findingId, patch }: { findingId: string; patch: DamagePatch }) => api.patch<DamageFinding>(`/damage/${findingId}`, patch),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useRerun(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<{ queued: boolean }>(`/claims/${claimId}/rerun`),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useDecide(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: DecisionInput) => api.post<DecisionResponse>(`/claims/${claimId}/decisions`, body),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useReviewDecision() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ decisionId, approve, note, amountOverride }: { decisionId: string; approve: boolean; note?: string; amountOverride?: number | null }) =>
      api.post<Decision>(`/decisions/${decisionId}/review`, { approve, note: note || null, amount_override: amountOverride ?? null }),
    onSuccess: (decision) => invalidateClaim(client, decision.claim_id),
  })
}

export function useAssignClaim(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (userId: string | null) => api.post<ClaimSummary>(`/claims/${claimId}/assign`, { user_id: userId }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useReviewFlag(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ flagId, status, note }: { flagId: string; status: 'CONFIRMED' | 'DISMISSED' | 'OPEN'; note?: string }) =>
      api.post<{ id: string; status: string }>(`/flags/${flagId}/review`, { status, note: note || null }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useQueue<T extends ClaimSummary = ClaimSummary>(name: QueueName, scope: QueueScope = 'all', options: { refetchInterval?: number | false; enabled?: boolean } = {}) {
  return useQuery({
    queryKey: qk.queue(name, scope),
    queryFn: () => api.get<ListResponse<T>>(`/queues/${name}`, { scope }),
    refetchInterval: options.refetchInterval,
    enabled: options.enabled ?? true,
  })
}

export function useApprovalsQueue(refetchInterval: number | false = 30_000) {
  return useQueue<ApprovalItem>('approvals', 'all', { refetchInterval })
}

export function useOpenSiuCase(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (notes: string) => api.post<{ id: string; status: string }>(`/claims/${claimId}/siu-case`, { notes: notes || null }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useUpdateSiuCase(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ caseId, status, outcomeNote, leakageAmount }: { caseId: string; status: SiuStatus; outcomeNote?: string; leakageAmount?: number | null }) =>
      api.patch<{ id: string; status: string }>(`/siu-cases/${caseId}`, { status, outcome_note: outcomeNote || null, leakage_amount: leakageAmount ?? null }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useClaimGraph(claimId: string | undefined, hops: number) {
  return useQuery({
    queryKey: qk.graph(claimId ?? '', hops),
    queryFn: () => api.get<ClaimGraph>(`/claims/${claimId}/graph`, { hops }),
    enabled: !!claimId,
    placeholderData: keepPreviousData,
  })
}

export function useTimeline(claimId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: qk.timeline(claimId ?? ''),
    queryFn: () => api.get<Timeline>(`/claims/${claimId}/timeline`),
    enabled: !!claimId && enabled,
  })
}

export function useCreateMessage(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ kind, note }: { kind: MessageKind; note?: string }) => api.post<MessageDraftResponse>(`/claims/${claimId}/messages`, { kind, note: note || null }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useSendMessage(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ messageId, subject, body }: { messageId: string; subject: Bi; body: Bi }) =>
      api.post<{ id: string; status: string }>(`/messages/${messageId}/send`, { subject, body }),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

export function useDiscardMessage(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (messageId: string) => api.post<{ id: string; status: string }>(`/messages/${messageId}/discard`),
    onSuccess: () => invalidateClaim(client, claimId),
  })
}

// ------------------------------------------------------------------------------------------ surveys

export function useCreateSurvey(claimId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { surveyor_user_id?: string | null; reason: string; due_hours: number }) => api.post<SurveyCreateResponse>(`/claims/${claimId}/surveys`, body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: qk.surveys })
      return invalidateClaim(client, claimId)
    },
  })
}

export function useSurveys(enabled = true) {
  return useQuery({ queryKey: qk.surveys, queryFn: () => api.get<ListResponse<SurveyListItem>>('/surveys'), enabled })
}

export function useCompleteSurvey() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ surveyId, body }: { surveyId: string; claimId: string; body: { summary: string; estimated_cost?: number | null; findings: DamageInput[] } }) =>
      api.post<{ id: string; status: string }>(`/surveys/${surveyId}/complete`, body),
    onSuccess: (_data, variables) => {
      void client.invalidateQueries({ queryKey: qk.surveys })
      return invalidateClaim(client, variables.claimId)
    },
  })
}

// ------------------------------------------------------------------------------------------ dashboard

export function useDashboard(days: number) {
  return useQuery({
    queryKey: qk.dashboard(days),
    queryFn: () => api.get<DashboardMetrics>('/dashboard', { days }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  })
}

// ------------------------------------------------------------------------------------------ admin: configuration

export function useConfigs(kind: ConfigKind, enabled = true) {
  return useQuery({ queryKey: qk.configs(kind), queryFn: () => api.get<ListResponse<ConfigKeyInfo>>(`/admin/configs/${kind}`), enabled })
}

export function useConfigVersions<C = Record<string, unknown>>(kind: ConfigKind, key: string | undefined) {
  return useQuery({
    queryKey: qk.configVersions(kind, key ?? ''),
    queryFn: () => api.get<ListResponse<ConfigVersion<C>>>(`/admin/configs/${kind}/${key}/versions`),
    enabled: !!key,
  })
}

export function useConfigVersion<C = Record<string, unknown>>(kind: ConfigKind, key: string | undefined, version: number | null | undefined) {
  return useQuery({
    queryKey: qk.configVersion(kind, key ?? '', version ?? 0),
    queryFn: () => api.get<ConfigVersion<C>>(`/admin/configs/${kind}/${key}/versions/${version}`),
    enabled: !!key && !!version,
  })
}

function invalidateConfig(client: QueryClient, kind: ConfigKind, key: string) {
  return Promise.all([
    client.invalidateQueries({ queryKey: qk.configs(kind) }),
    client.invalidateQueries({ queryKey: qk.configVersions(kind, key) }),
    client.invalidateQueries({ queryKey: ['configVersion', kind, key] }),
    client.invalidateQueries({ queryKey: qk.meta }),
    client.invalidateQueries({ queryKey: qk.authority }),
  ])
}

export function useCreateDraft<C = Record<string, unknown>>(kind: ConfigKind, key: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ content, notes }: { content: C; notes?: string }) =>
      api.post<ConfigVersion<C>>(`/admin/configs/${kind}/${key}/drafts`, { content, notes: notes || null }),
    onSuccess: () => invalidateConfig(client, kind, key),
  })
}

export function useTestVersion(kind: ConfigKind, key: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (version: number) => api.post<TestReport>(`/admin/configs/${kind}/${key}/versions/${version}/test`),
    onSuccess: () => invalidateConfig(client, kind, key),
  })
}

export function usePublishVersion<C = Record<string, unknown>>(kind: ConfigKind, key: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (version: number) => api.post<ConfigVersion<C>>(`/admin/configs/${kind}/${key}/versions/${version}/publish`),
    onSettled: () => invalidateConfig(client, kind, key),
  })
}

export function useEvaluateRule() {
  return useMutation({ mutationFn: (body: { jdm: JdmGraph; input: unknown }) => api.post<EvaluateResponse>('/admin/rules/evaluate', body) })
}

/**
 * Role ceilings from the published "authority" settings. Readable by admins, supervisors and SIU only;
 * officers get a 403 and the UI falls back to the personal limit (see useMyAuthority).
 */
export function useAuthoritySettings(enabled: boolean) {
  return useQuery({
    queryKey: qk.authority,
    queryFn: async () => {
      const keys = await api.get<ListResponse<ConfigKeyInfo>>('/admin/configs/SETTINGS')
      const info = keys.items.find((k) => k.key === 'authority')
      if (!info?.published_version) return null
      const version = await api.get<ConfigVersion<AuthoritySettings>>(`/admin/configs/SETTINGS/authority/versions/${info.published_version}`)
      return version.content
    },
    enabled,
    staleTime: 10 * 60 * 1000,
    retry: false,
  })
}

/** Effective approval authority of the signed-in user: personal limit capped by the role ceiling. */
export function useMyAuthority(user: User | null): { limit: number | null; known: boolean; unlimited: boolean } {
  const fromServer = user?.effective_authority
  const roles = user?.roles ?? []
  const canRead = roles.some((r) => r === 'admin' || r === 'supervisor' || r === 'siu')
  const settings = useAuthoritySettings(fromServer === undefined && canRead && roles.some((r) => r === 'officer' || r === 'supervisor' || r === 'committee'))
  if (fromServer !== undefined) return { limit: fromServer, known: true, unlimited: fromServer === null }
  const personal = user?.authority_limit ?? null
  const limits = settings.data?.limits
  let ceiling: number | null | undefined
  if (limits) {
    if (roles.includes('committee')) ceiling = limits.committee
    else if (roles.includes('supervisor')) ceiling = limits.supervisor
    else if (roles.includes('officer')) ceiling = limits.officer
  }
  if (ceiling === undefined) {
    // Ceiling unknown (officers cannot read settings): a personal limit is still an upper bound we know.
    return personal !== null ? { limit: personal, known: true, unlimited: false } : { limit: null, known: false, unlimited: false }
  }
  if (ceiling === null) return personal !== null ? { limit: personal, known: true, unlimited: false } : { limit: null, known: true, unlimited: true }
  const limit = personal !== null ? Math.min(personal, ceiling) : ceiling
  return { limit, known: true, unlimited: false }
}

// ------------------------------------------------------------------------------------------ admin: users

/** Active surveyors with their open workload (any claims decider may read it). */
export function useSurveyors() {
  return useQuery({
    queryKey: ['surveyors'],
    queryFn: () => api.get<ListResponse<SurveyorOption>>('/users/surveyors'),
    retry: false,
  })
}

export function useUsers(role?: string, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: qk.users(role),
    queryFn: () => api.get<ListResponse<AdminUser>>('/admin/users', { role }),
    enabled: options.enabled ?? true,
    retry: false,
  })
}

export function useCreateUser() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: UserCreateInput) => api.post<AdminUser>('/admin/users', body),
    onSuccess: () => client.invalidateQueries({ queryKey: ['users'] }),
  })
}

export function useUpdateUser() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, patch }: { userId: string; patch: UserPatchInput }) => api.patch<AdminUser>(`/admin/users/${userId}`, patch),
    onSuccess: () => client.invalidateQueries({ queryKey: ['users'] }),
  })
}

// ------------------------------------------------------------------------------------------ admin: pricing

export function usePriceList(filters: { make?: string; part?: string; limit?: number; offset?: number }) {
  const query: QueryParams = { make: filters.make, part: filters.part, limit: filters.limit ?? 200, offset: filters.offset ?? 0 }
  return useQuery({
    queryKey: qk.priceList(query),
    queryFn: () => api.get<ListResponse<PriceItem>>('/admin/price-list', query),
    placeholderData: keepPreviousData,
  })
}

export function useAddPrice() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: PriceItemInput) => api.post<{ id: string }>('/admin/price-list', body),
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: ['priceList'] }), client.invalidateQueries({ queryKey: ['priceGaps'] })]),
  })
}

export function useDeletePrice() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.del(`/admin/price-list/${id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: ['priceList'] }),
  })
}

export function useImportPrices() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file, file.name)
      return api.upload<PriceImportResult>('/admin/price-list/import', form)
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['priceList'] }),
  })
}

export function useLaborRates() {
  return useQuery({ queryKey: qk.laborRates, queryFn: () => api.get<ListResponse<LaborRate>>('/admin/labor-rates') })
}

export function useUpsertLaborRate() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { region: string; rate_per_hour: number; paint_per_panel: number }) => api.put<{ id: string }>('/admin/labor-rates', body),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.laborRates }),
  })
}

export function usePriceGaps(includeResolved: boolean) {
  return useQuery({
    queryKey: qk.priceGaps(includeResolved),
    queryFn: () => api.get<ListResponse<PriceGap>>('/admin/reports/price-list-gaps', { include_resolved: includeResolved }),
  })
}

// ------------------------------------------------------------------------------------------ admin: webhooks, data, audit

export function useWebhooks() {
  return useQuery({ queryKey: qk.webhooks, queryFn: () => api.get<WebhookList>('/admin/webhooks') })
}

export function useCreateWebhook() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: WebhookInput) => api.post<{ id: string }>('/admin/webhooks', body),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.webhooks }),
  })
}

export function useDeleteWebhook() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.del(`/admin/webhooks/${id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.webhooks }),
  })
}

export function useWebhookDeliveries() {
  return useQuery({
    queryKey: qk.deliveries,
    queryFn: () => api.get<ListResponse<WebhookDelivery>>('/admin/webhooks/deliveries', { limit: 100 }),
    refetchInterval: 30_000,
  })
}

export function useBulkImport() {
  return useMutation({
    mutationFn: ({ claims, photos }: { claims: File; photos?: File | null }) => {
      const form = new FormData()
      form.append('claims_jsonl', claims, claims.name)
      if (photos) form.append('photos_zip', photos, photos.name)
      return api.upload<BulkImportResult>('/admin/bulk-import', form)
    },
  })
}

export function useExportCorrections() {
  return useMutation({ mutationFn: (onlyNew: boolean) => apiBlob('/admin/training/corrections', { query: { only_new: onlyNew } }) })
}

export function useAuditLog(filters: { claim_id?: string; action?: string; limit: number; offset: number }) {
  const query: QueryParams = { claim_id: filters.claim_id, action: filters.action, limit: filters.limit, offset: filters.offset }
  return useQuery({
    queryKey: qk.audit(query),
    queryFn: () => api.get<ListResponse<AuditLogItem>>('/admin/audit', query),
    placeholderData: keepPreviousData,
  })
}

