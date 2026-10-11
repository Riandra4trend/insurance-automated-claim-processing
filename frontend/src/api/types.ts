/**
 * Response and request shapes of the Claim Triage API (/api/v1).
 * Mirrors backend/app/api/views.py and the route handlers; verified against live responses.
 */

/** Bilingual label: every label object returned by the API. */
export interface Bi {
  id: string
  en: string
}

export type Role = 'policyholder' | 'officer' | 'supervisor' | 'committee' | 'siu' | 'surveyor' | 'admin'
export const ALL_ROLES: Role[] = ['policyholder', 'officer', 'supervisor', 'committee', 'siu', 'surveyor', 'admin']

export type ClaimType = 'MOTOR_OD' | 'MOTOR_TL' | 'MOTOR_TPL' | 'HEALTH'
export type ClaimStatus =
  | 'DRAFT'
  | 'SUBMITTED'
  | 'PROCESSING'
  | 'AWAITING_DOCUMENTS'
  | 'TRIAGED'
  | 'IN_REVIEW'
  | 'PENDING_APPROVAL'
  | 'INFO_REQUESTED'
  | 'REFERRED_TO_SIU'
  | 'APPROVED'
  | 'DECLINED'
  | 'WITHDRAWN'
  | 'CLOSED'
export type RecommendationStatus =
  | 'FAST_TRACK_APPROVE'
  | 'REQUIRES_REVIEW'
  | 'REQUEST_MORE_INFO'
  | 'REFER_TO_INVESTIGATION'
  | 'LIKELY_NOT_COVERED'
export type DecisionType = 'APPROVE' | 'DECLINE' | 'REQUEST_INFO' | 'REFER_TO_INVESTIGATION' | 'ESCALATE'
export type DecisionStatus = 'FINAL' | 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED' | 'SUPERSEDED'
export type PipelineStatus = 'IDLE' | 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED'
export type CheckStatus = 'PASS' | 'FAIL' | 'WARN' | 'INFO' | 'NOT_EVALUATED'
export type Severity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
export type FlagStatus = 'OPEN' | 'CONFIRMED' | 'DISMISSED'
export type FieldStatus = 'EXTRACTED' | 'NEEDS_REVIEW' | 'ACCEPTED' | 'CORRECTED' | 'MISSING'
export type DamageSeverity = 'MINOR' | 'MODERATE' | 'SEVERE'
export type RepairAction = 'REPAINT' | 'REPAIR' | 'REPLACE'
export type DamageType = 'DENT' | 'SCRATCH' | 'CRACK' | 'SHATTERED_GLASS' | 'BROKEN_LAMP' | 'TEAR'
export type SiuStatus = 'OPEN' | 'INVESTIGATING' | 'CONFIRMED_FRAUD' | 'CONFIRMED_LEAKAGE' | 'CLEARED'
export type MessageKind = 'MISSING_DOCUMENTS' | 'RETAKE_REQUEST' | 'STATUS_UPDATE' | 'DECLINE_EXPLANATION'
export type MessageStatus = 'DRAFT' | 'SENT' | 'DISCARDED'
export type ChecklistItemStatus = 'SATISFIED' | 'SATISFIED_BY_SYSTEM' | 'PENDING_CLASSIFICATION' | 'NEEDS_RETAKE' | 'MISSING'
export type DataClass = 'REAL' | 'SYNTHETIC' | 'DEIDENTIFIED'
export type ConfigKind = 'RULE' | 'CHECKLIST' | 'SETTINGS'
export type ConfigStatus = 'DRAFT' | 'PUBLISHED' | 'ARCHIVED'
export type QueueName = 'officer' | 'approvals' | 'siu' | 'surveyor' | 'audit-sample' | 'manual'
export type QueueScope = 'mine' | 'unassigned' | 'all'

// ------------------------------------------------------------------------------------------ auth

export interface User {
  id: string
  username: string
  full_name: string
  roles: Role[]
  locale?: string | null
  authority_limit?: number | null
  branch?: string | null
  /** Personal limit capped by the role ceiling; null = unlimited, 0 = no approval authority (from /auth/me). */
  effective_authority?: number | null
  role_limits?: Record<string, number | null>
}

export interface SurveyorOption {
  id: string
  full_name: string
  region: string | null
  open_surveys: number
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user: User
}

export interface KeycloakConfig {
  url: string
  realm: string
  client_id: string
}

export interface AuthConfig {
  mode: 'local' | 'keycloak'
  keycloak: KeycloakConfig | null
  environment: 'development' | 'staging' | 'production' | string
}

export interface RegisterRequest {
  username: string
  password: string
  full_name: string
  policy_number: string
  nik: string
  phone?: string
  email?: string
}

// ------------------------------------------------------------------------------------------ meta

export interface ChecklistConfigItem {
  key: string
  doc_type: string
  slot: string | null
  required: boolean
  blocking: boolean
  min_count: number
  required_if: string | null
}

export interface ChecklistConfig {
  items: ChecklistConfigItem[]
  description?: string
}

export interface Meta {
  claim_types: ClaimType[]
  perils: string[]
  extensions: string[]
  doc_types: Record<string, Bi>
  photo_slots: Record<string, { label: Bi; hint: Bi }>
  checklists: Record<string, ChecklistConfig>
  claim_statuses: Record<string, Bi>
  recommendations: Record<string, Bi>
  decision_reasons: Record<string, { types: DecisionType[]; label: Bi }>
  parts: Record<string, { label: Bi; group: string; zone: string }>
  damage_types: Record<string, Bi>
  limits: { max_files_per_claim: number; max_file_mb: number; max_pdf_pages: number; accepted: string[] }
  features: { p1: boolean; health_claims: boolean; llm: boolean; hide_recommendation_until_evidence_viewed: boolean }
}

// ------------------------------------------------------------------------------------------ claims

export interface ClaimSummary {
  id: string
  claim_number: string
  claim_type: ClaimType
  status: ClaimStatus
  status_label: Bi | null
  channel: string
  policy_number: string | null
  incident_date: string | null
  peril: string | null
  submitted_at: string | null
  created_at: string
  recommendation_status: RecommendationStatus | null
  recommendation_title: Bi | null
  recommendation_confidence: number | null
  fraud_score: number | null
  damage_low: number | null
  damage_high: number | null
  net_payable_low: number | null
  net_payable_high: number | null
  queue: string | null
  priority_score: number | null
  sla_due_at: string | null
  sla_paused: boolean
  sla_breached: boolean
  assigned_to: string | null
  assigned_to_user_id: string | null
  approval_role_required: string | null
  pipeline_status: PipelineStatus | null
  audit_sample: boolean
  data_class: DataClass
  approved_amount: number | null
}

export interface ListResponse<T> {
  items: T[]
  limit?: number
  offset?: number
}

export interface Party {
  id: string
  kind: string
  name: string
  nik: string | null
  phone: string | null
  email: string | null
  bank_name: string | null
  bank_account: string | null
  bank_account_holder: string | null
  address: string | null
  masked: boolean
}

export interface PolicyVehicle {
  id: string
  plate: string | null
  chassis_number: string | null
  make: string | null
  model: string | null
  year: number | null
  color: string | null
  category: string | null
  market_value: number | null
}

export interface Endorsement {
  date?: string
  type?: string
  from?: unknown
  to?: unknown
  [key: string]: unknown
}

export interface Policy {
  policy_number: string
  insured_name: string
  insured_kind: string | null
  coverage_type: string
  period_start: string
  period_end: string
  original_inception_date: string | null
  sum_insured: number
  deductible_amount: number | null
  extensions: string[]
  tpl_limit: number | null
  status: string
  endorsements: Endorsement[] | null
  source: string | null
  fetched_at: string | null
  vehicles: PolicyVehicle[]
}

export interface ChecklistItem {
  key: string
  doc_type: string
  slot: string | null
  required: boolean
  blocking: boolean
  min_count: number
  status: ChecklistItemStatus
  count: number
  file_ids: string[]
  label: Bi
  hint: Bi | null
}

export interface ChecklistSummary {
  missing_required: number
  missing_nonblocking: number
  missing_optional: number
  needs_retake: number
  pending: number
  complete: boolean
}

export interface Checklist {
  claim_type: string
  version: number
  items: ChecklistItem[]
  summary: ChecklistSummary
}

export interface QualityIssue {
  code: string
  severity: 'fail' | 'warn'
  value: number
  threshold: number
  title: Bi
  message: Bi
}

export interface FileView {
  id: string
  filename: string
  kind: string
  size_bytes: number
  page_count: number
  declared_type: string | null
  declared_slot: string | null
  status: string
  uploaded_at: string
  needs_retake: boolean
  retake_dismissed: boolean
  quality_issues: QualityIssue[]
  processing_error: string | null
  download_url: string
  superseded_by_file_id: string | null
}

export interface ExifInfo {
  present?: boolean
  datetime_original?: string | null
  make?: string | null
  model?: string | null
  software?: string | null
  gps?: { lat: number; lon: number } | null
  edited?: boolean
  editing_tool?: string | null
}

export interface PageQuality {
  kind?: string
  needs_retake?: boolean
  issues?: { code: string; severity: string; value: number; threshold: number }[]
  metrics?: Record<string, number>
}

/** Normalised [x0, y0, x1, y1] in 0..1 of the page image. */
export type BBox = [number, number, number, number]

export interface PageView {
  id: string
  file_id: string
  document_id: string | null
  page_index: number
  width: number | null
  height: number | null
  image_url: string | null
  page_class: string | null
  class_confidence: number | null
  class_source: string | null
  is_photo: boolean
  ocr_engine: string | null
  ocr_confidence: number | null
  readable: boolean | null
  needs_retake: boolean
  quality: PageQuality | null
  viewpoint: string | null
  viewpoint_confidence: number | null
  viewpoint_source: string | null
  vehicle_detected: boolean | null
  vehicle_bbox: BBox | null
  dominant_color: string | null
  plate_text: string | null
  plate_confidence: number | null
  chassis_text: string | null
  exif: ExifInfo
  duplicate_of_page_id: string | null
}

export interface OcrLine {
  id: string
  text: string
  conf: number
  bbox: BBox
}

export interface PageDetail extends PageView {
  ocr_lines: OcrLine[]
  class_scores: Record<string, number | boolean> | null
}

export interface LineItem {
  line: number
  description: string
  kind: string
  qty: number
  unit_price: number | null
  total: number
  page_id: string | null
  bbox: BBox | null
}

export interface ExtractedField {
  id: string
  document_id: string
  doc_type: string
  page_id: string | null
  field_name: string
  label: Bi
  value: unknown
  raw_text: string | null
  confidence: number | null
  bbox: BBox | null
  status: FieldStatus
  source: string | null
  is_key_field: boolean
  validation: { valid?: boolean; codes?: string[]; note?: string | null; [key: string]: unknown } | null
  reviewed_at: string | null
}

export interface ClaimDocument {
  id: string
  doc_type: string
  label: Bi | null
  file_id: string
  status: string
  classification_confidence: number | null
  extraction_status: string | null
  page_ids: string[]
  fields: ExtractedField[]
}

/** Evidence behind a check / flag / reason. Either a page (optionally with a box) or a document / field. */
export interface EvidenceItem {
  page_id?: string | null
  document_id?: string | null
  field_id?: string | null
  field?: string | null
  doc_type?: string | null
  bbox?: BBox | null
  line?: number | null
  other_claim?: string | null
}

export interface Check {
  id: string
  category: string
  code: string
  status: CheckStatus
  severity: Severity
  hard: boolean
  params: Record<string, unknown>
  evidence: EvidenceItem[]
  rule_key: string | null
  rule_version: number | null
  source: string | null
  title: Bi
  message: Bi
}

export interface Flag {
  id: string
  category: string
  code: string
  severity: Severity
  weight: number
  critical: boolean
  params: Record<string, unknown>
  evidence: EvidenceItem[]
  status: FlagStatus
  review_note: string | null
  reviewed_at: string | null
  title: Bi
  message: Bi
}

export interface DamageFinding {
  id: string
  page_id: string | null
  part: string
  part_label: Bi
  damage_type: DamageType | string
  damage_label: Bi
  severity: DamageSeverity | null
  repair_action: RepairAction | null
  confidence: number | null
  bbox: BBox | null
  polygon: [number, number][] | null
  area_ratio: number | null
  source: string
  model_version: string | null
  status: 'ACTIVE' | 'REJECTED' | string
  note: string | null
}

export interface Reason {
  code: string
  polarity: '+' | '-'
  severity: Severity
  title: Bi
  message: Bi
  evidence: EvidenceItem[]
  source: string
}

export interface NextStep {
  code: string
  params: Record<string, unknown>
  text: Bi
}

export interface PartCost {
  part: string
  action: RepairAction | string
  severity: DamageSeverity | string
  confidence: number
  low: number
  high: number
  parts_low: number
  parts_high: number
  labor_low: number
  labor_high: number
  paint: number
  price_source: string | null
  gap: boolean
  finding_ids: string[]
}

export interface DamageCost {
  low: number
  high: number
  confidence: number
  parts: PartCost[]
  gaps: string[]
  region: string
  vehicle: string
}

export interface PayableBreakdown {
  gross_low: number | null
  gross_high: number | null
  deductible_low: number | null
  deductible_high: number | null
  net_low: number | null
  net_high: number | null
  basis: string | null
  cap?: number | null
  deductible_rule?: { fixed: number; pct: number; min: number }
  notes: string[]
  damage?: DamageCost | null
}

export interface HiddenRecommendation {
  hidden: true
  reason: Bi
}

export interface VisibleRecommendation {
  hidden: false
  id: string
  status: RecommendationStatus
  title: Bi | null
  confidence: number
  raw_confidence: number
  damage_low: number | null
  damage_high: number | null
  gross_low: number | null
  gross_high: number | null
  net_payable_low: number | null
  net_payable_high: number | null
  deductible: number | null
  fraud_score: number | null
  reasons: Reason[]
  next_step: NextStep | null
  narrative: Bi | null
  narrative_source: string | null
  payable_breakdown: PayableBreakdown | null
  routing: Record<string, unknown> | null
  model_versions: Record<string, unknown> | null
  rule_versions: Record<string, number> | null
  created_at: string
}

export type RecommendationView = HiddenRecommendation | VisibleRecommendation

export interface Decision {
  id: string
  claim_id: string
  decision_type: DecisionType
  reason_code: string
  reason_label: Bi | null
  notes: string | null
  amount_approved: number | null
  status: DecisionStatus
  required_approval_role: string | null
  decided_by: string | null
  decided_role: string | null
  approved_by: string | null
  approval_note: string | null
  approved_at: string | null
  agrees_with_recommendation: boolean | null
  recommendation_status: RecommendationStatus | null
  requested_items: Array<string | Bi> | null
  created_at: string
}

export interface SiuCase {
  id: string
  status: SiuStatus
  reason_codes: string[] | null
  notes: string | null
  outcome_note: string | null
  leakage_amount: number | null
  opened_at: string
  closed_at: string | null
}

export interface ClaimSurvey {
  id: string
  surveyor: string | null
  reason: string
  status: 'ASSIGNED' | 'COMPLETED' | 'CANCELLED' | string
  due_at: string | null
  report: SurveyReport | null
  completed_at: string | null
}

export interface SurveyReport {
  summary?: string
  estimated_cost?: number | null
  findings_added?: number
  [key: string]: unknown
}

export interface ClaimMessage {
  id: string
  kind: MessageKind
  subject: Bi
  body: Bi
  source?: string
  status?: MessageStatus
  created_at?: string
  sent_at: string | null
}

export interface ClaimDetail extends ClaimSummary {
  incident_time: string | null
  incident_location: string | null
  incident_lat: number | null
  incident_lon: number | null
  incident_region: string | null
  narrative: string | null
  third_party_involved: boolean
  driver_name: string | null
  workshop_name: string | null
  loss_kind: string | null
  pipeline_error: string | null
  triaged_at: string | null
  decided_at: string | null
  claimant: Party | null
  policy: Policy | null
  vehicle_id: string | null
  checklist: Checklist | null
  files: FileView[]
  pages: PageView[]
  documents: ClaimDocument[]
  checks: Check[]
  flags: Flag[]
  damage_findings: DamageFinding[]
  recommendation: RecommendationView | null
  decisions: Decision[]
  siu_cases: SiuCase[]
  surveys: ClaimSurvey[]
  messages: ClaimMessage[]
}

export interface RetakeRequest {
  file_id: string
  filename: string
  slot: string | null
  declared_type: string | null
  issues: QualityIssue[]
}

/** Policyholder view of a claim (GET /claims/{id}/status, and GET /claims/{id} for policyholders). */
export interface CustomerStatus {
  id: string
  claim_number: string
  claim_type: ClaimType
  status: ClaimStatus
  status_label: Bi | null
  stage: number
  stages: string[]
  policy_number: string | null
  incident_date: string | null
  incident_time: string | null
  incident_location: string | null
  peril: string | null
  narrative: string | null
  third_party_involved: boolean
  driver_name: string | null
  workshop_name: string | null
  submitted_at: string | null
  processing: boolean
  checklist: Checklist | null
  files: FileView[]
  retake_requests: RetakeRequest[]
  messages: ClaimMessage[]
  approved_amount: number | null
  can_upload: boolean
  can_submit: boolean
  can_withdraw: boolean
  photo_guidance: Record<string, { label: Bi; hint: Bi }>
}

export interface PartyInput {
  name?: string
  nik?: string
  phone?: string
  email?: string
  address?: string
  bank_name?: string
  bank_account?: string
  bank_account_holder?: string
}

export interface ClaimInput {
  claim_type: ClaimType
  policy_number?: string
  incident_date?: string
  incident_time?: string
  incident_location?: string
  incident_lat?: number
  incident_lon?: number
  peril?: string
  narrative?: string
  third_party_involved?: boolean
  driver_name?: string
  workshop_name?: string
  claimant?: PartyInput
  data_class?: DataClass
}

export type ClaimPatch = Partial<Omit<ClaimInput, 'claim_type' | 'data_class'>>

export interface UploadOk {
  ok: true
  duplicate: boolean
  file: FileView
  quality_issues: QualityIssue[]
  message: { title: Bi; message: Bi } | null
}

export interface UploadFailed {
  ok: false
  filename: string
  error: { code: string; message: Bi }
}

export type UploadResult = UploadOk | UploadFailed

export interface UploadResponse {
  results: UploadResult[]
  checklist: Checklist | null
}

// ------------------------------------------------------------------------------------------ queues & review

export interface ApprovalItem extends ClaimSummary {
  pending_decision: Decision | null
}

export interface TimelineEvent {
  at: string
  action: string
  actor: string
  details: Record<string, unknown> | null
}

export interface PipelineStep {
  name: string
  status: string
  ms: number | null
  detail?: Record<string, unknown> | null
  error?: string | null
}

export interface PipelineRun {
  id: string
  kind: string
  trigger: string | null
  status: string
  started_at: string
  duration_ms: number | null
  steps: PipelineStep[] | null
  rule_versions: Record<string, number> | null
  model_versions: Record<string, unknown> | null
  error: string | null
}

export interface Timeline {
  events: TimelineEvent[]
  pipeline_runs: PipelineRun[]
  incident_date: string | null
  submitted_at: string | null
}

export type GraphNodeKind = 'claim' | 'person' | 'phone' | 'bank' | 'address' | 'workshop' | 'vehicle'

export interface GraphNode {
  id: string
  kind: GraphNodeKind
  label: string
  root?: boolean
  status?: string
  historical?: boolean
  outcome?: string | null
}

export interface GraphEdge {
  source: string
  target: string
  kind: string
}

export interface ClaimGraph {
  nodes: GraphNode[]
  edges: GraphEdge[]
  linked_claims: number
  linked_claim_numbers: string[]
  truncated: boolean
}

export interface DecisionInput {
  decision_type: DecisionType
  reason_code: string
  notes?: string
  amount_approved?: number
  requested_items?: Array<string | Bi>
}

export interface DecisionResponse {
  decision: Decision
  claim: ClaimSummary
}

export interface DamageInput {
  part: string
  damage_type: string
  severity?: DamageSeverity
  repair_action?: RepairAction
  page_id?: string
  bbox?: BBox
  area_ratio?: number
  note?: string
}

export interface DamagePatch {
  status?: 'ACTIVE' | 'REJECTED'
  severity?: DamageSeverity
  repair_action?: RepairAction
  note?: string
}

export interface SurveyListItem {
  id: string
  claim: ClaimSummary | null
  reason: string
  status: string
  due_at: string | null
  report: SurveyReport | null
  completed_at: string | null
}

export interface SurveyCreateResponse {
  id: string
  status: string
  due_at: string
  surveyor_user_id: string
}

export interface MessageDraftResponse {
  id: string
  kind: MessageKind
  subject: Bi
  body: Bi
  source: string
  status: MessageStatus
}

// ------------------------------------------------------------------------------------------ dashboard

export interface DashboardMetrics {
  period_days: number
  volume: { created: number; submitted: number; by_day: Record<string, number>; by_status: Record<string, number> }
  triage: {
    triaged_automatically_pct: number | null
    latency_minutes_p50: number | null
    latency_minutes_p95: number | null
    pipeline_seconds_p95: number | null
    recommendation_mix: Record<string, number>
  }
  cycle_time_hours: { p50: number | null; p90: number | null }
  officer_handling_minutes: { p50: number | null; p90: number | null }
  overrides: {
    decisions: number
    override_rate_pct: number | null
    by_recommendation: Record<string, { decisions: number; overrides: number }>
  }
  extraction: { reviewed_key_fields: number; corrections: number; accuracy_pct: number | null }
  fraud: { referrals: number; closed: number; confirmed: number; hit_rate_pct: number | null }
  damage_estimate: { within_20pct: number; approved_with_estimate: number; accuracy_pct: number | null }
  completeness: { complete_at_submission_pct: number | null }
  stp_readiness: { fast_track_decisions_90d: number; agreement_pct: number | null; gate_pct: number; ready: boolean }
  price_list_gaps_open: number
  sla: { breached_open: number }
  generated_at: string
}

// ------------------------------------------------------------------------------------------ admin: configuration

export interface ConfigKeyInfo {
  key: string
  latest_version: number
  published_version: number | null
  description: string | null
}

export interface TestResult {
  name: string
  passed: boolean
  actual?: unknown
  error?: string
}

export interface TestReport {
  errors?: string[]
  passed?: boolean
  total?: number
  results?: TestResult[]
}

export interface ConfigVersion<C = Record<string, unknown>> {
  id: string
  kind: ConfigKind
  key: string
  version: number
  status: ConfigStatus
  notes: string | null
  content: C
  test_report: TestReport | null
  created_at: string
  published_at: string | null
}

export interface JdmColumn {
  id: string
  name: string
  field: string
}

export interface JdmRule {
  _id: string
  _description?: string
  [column: string]: string | undefined
}

export interface JdmDecisionTableContent {
  hitPolicy: 'first' | 'collect' | string
  inputs: JdmColumn[]
  outputs: JdmColumn[]
  rules: JdmRule[]
  [key: string]: unknown
}

export interface JdmNode {
  id: string
  type: string
  name?: string
  position?: { x: number; y: number }
  content?: unknown
  [key: string]: unknown
}

export interface JdmEdge {
  id: string
  sourceId: string
  targetId: string
  type?: string
  [key: string]: unknown
}

export interface JdmGraph {
  nodes: JdmNode[]
  edges: JdmEdge[]
  [key: string]: unknown
}

export interface RuleTest {
  name?: string
  input?: Record<string, unknown>
  expect?: unknown
  expect_absent?: string[]
  [key: string]: unknown
}

export interface RuleContent {
  description?: string
  jdm: JdmGraph
  tests: RuleTest[]
  [key: string]: unknown
}

export interface EvaluateResponse {
  errors: string[]
  report?: TestReport
}

export interface AuthoritySettings {
  description?: string
  limits: { officer: number | null; supervisor: number | null; committee: number | null; [role: string]: number | null }
  decline_requires_role?: string
  [key: string]: unknown
}

export type BusinessSettings = Record<string, unknown>

// ------------------------------------------------------------------------------------------ admin: users, pricing, webhooks, data

export interface AdminUser {
  id: string
  username: string
  full_name: string
  roles: Role[]
  authority_limit: number | null
  effective_authority: number | null
  branch: string | null
  region: string | null
  email: string | null
  active: boolean
  max_open_claims: number
  last_login_at: string | null
}

export interface UserCreateInput {
  username: string
  full_name: string
  roles: Role[]
  password?: string
  authority_limit?: number | null
  branch?: string | null
  region?: string | null
  email?: string | null
  max_open_claims?: number
  active?: boolean
}

export interface UserPatchInput {
  full_name?: string
  roles?: Role[]
  password?: string
  authority_limit?: number
  clear_authority_limit?: boolean
  branch?: string | null
  max_open_claims?: number
  active?: boolean
}

export interface PriceItem {
  id: string
  make: string
  model: string
  year_from: number
  year_to: number
  part: string
  price_low: number
  price_high: number
  source: string | null
  updated_at: string | null
}

export interface PriceItemInput {
  make: string
  model: string
  year_from: number
  year_to: number
  part: string
  price_low: number
  price_high: number
}

export interface PriceImportResult {
  added: number
  errors: { line: number; error: string }[]
}

export interface LaborRate {
  id: string
  region: string
  rate_per_hour: number
  paint_per_panel: number
}

export interface PriceGap {
  id: string
  make: string
  model: string
  year: number | null
  part: string
  occurrences: number
  first_seen_at: string | null
  last_seen_at: string | null
  resolved: boolean
}

export interface Webhook {
  id: string
  name: string
  url: string
  events: string[]
  active: boolean
  created_at: string
}

export interface WebhookList {
  events: string[]
  items: Webhook[]
}

export interface WebhookInput {
  name: string
  url: string
  secret: string
  events: string[]
  active?: boolean
}

export interface WebhookDelivery {
  id: string
  subscription_id: string
  event: string
  status: string
  attempts: number
  last_status_code: number | null
  last_error: string | null
  created_at: string
  delivered_at: string | null
}

export interface BulkImportResult {
  imported: number
  skipped_existing: number
  photos_indexed: number
  errors: { line: number; error: string }[]
  error_count: number
}

export interface AuditLogItem {
  id: string
  at: string
  actor: string | null
  roles: string[] | null
  action: string
  claim_id: string | null
  entity_type: string | null
  entity_id: string | null
  details: Record<string, unknown> | null
  ip: string | null
}
