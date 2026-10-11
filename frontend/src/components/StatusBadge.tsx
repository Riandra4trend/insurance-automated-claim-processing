import {
  AlertTriangle,
  Archive,
  Ban,
  CheckCircle2,
  CircleDashed,
  CircleDot,
  Clock,
  FastForward,
  FileQuestion,
  FileWarning,
  Gavel,
  Hourglass,
  Info,
  Loader2,
  PencilLine,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Undo2,
  XCircle,
} from 'lucide-react'
import type { ReactNode } from 'react'
import type { Bi } from '../api/types'
import { humanize, useI18n, type CodeGroup } from '../i18n'
import { Badge, type Tone } from './Badge'

type Style = { tone: Tone; icon: ReactNode }

const i = (Icon: typeof Info) => <Icon aria-hidden="true" />

const CLAIM: Record<string, Style> = {
  DRAFT: { tone: 'muted', icon: i(PencilLine) },
  SUBMITTED: { tone: 'info', icon: i(Send) },
  PROCESSING: { tone: 'info', icon: i(Loader2) },
  AWAITING_DOCUMENTS: { tone: 'warn', icon: i(FileWarning) },
  TRIAGED: { tone: 'accent', icon: i(Hourglass) },
  IN_REVIEW: { tone: 'accent', icon: i(Search) },
  PENDING_APPROVAL: { tone: 'warn', icon: i(Gavel) },
  INFO_REQUESTED: { tone: 'warn', icon: i(FileQuestion) },
  REFERRED_TO_SIU: { tone: 'fail', icon: i(ShieldAlert) },
  APPROVED: { tone: 'pass', icon: i(CheckCircle2) },
  DECLINED: { tone: 'fail', icon: i(XCircle) },
  WITHDRAWN: { tone: 'muted', icon: i(Undo2) },
  CLOSED: { tone: 'neutral', icon: i(Archive) },
}

const RECOMMENDATION: Record<string, Style> = {
  FAST_TRACK_APPROVE: { tone: 'pass', icon: i(FastForward) },
  REQUIRES_REVIEW: { tone: 'info', icon: i(Search) },
  REQUEST_MORE_INFO: { tone: 'warn', icon: i(FileQuestion) },
  REFER_TO_INVESTIGATION: { tone: 'fail', icon: i(ShieldAlert) },
  LIKELY_NOT_COVERED: { tone: 'fail', icon: i(Ban) },
}

const CHECK: Record<string, Style> = {
  PASS: { tone: 'pass', icon: i(CheckCircle2) },
  WARN: { tone: 'warn', icon: i(AlertTriangle) },
  FAIL: { tone: 'fail', icon: i(XCircle) },
  INFO: { tone: 'info', icon: i(Info) },
  NOT_EVALUATED: { tone: 'muted', icon: i(CircleDashed) },
}

const CHECKLIST: Record<string, Style> = {
  SATISFIED: { tone: 'pass', icon: i(CheckCircle2) },
  SATISFIED_BY_SYSTEM: { tone: 'pass', icon: i(ShieldCheck) },
  PENDING_CLASSIFICATION: { tone: 'info', icon: i(Loader2) },
  NEEDS_RETAKE: { tone: 'warn', icon: i(RotateCcw) },
  MISSING: { tone: 'fail', icon: i(CircleDashed) },
}

const FIELD: Record<string, Style> = {
  EXTRACTED: { tone: 'neutral', icon: i(CircleDot) },
  NEEDS_REVIEW: { tone: 'warn', icon: i(AlertTriangle) },
  ACCEPTED: { tone: 'pass', icon: i(CheckCircle2) },
  CORRECTED: { tone: 'accent', icon: i(PencilLine) },
  MISSING: { tone: 'fail', icon: i(CircleDashed) },
}

const SEVERITY: Record<string, Style> = {
  LOW: { tone: 'neutral', icon: i(Info) },
  MEDIUM: { tone: 'warn', icon: i(AlertTriangle) },
  HIGH: { tone: 'fail', icon: i(AlertTriangle) },
  CRITICAL: { tone: 'fail', icon: i(ShieldAlert) },
}

const DAMAGE_SEVERITY: Record<string, Style> = {
  MINOR: { tone: 'neutral', icon: i(CircleDot) },
  MODERATE: { tone: 'warn', icon: i(AlertTriangle) },
  SEVERE: { tone: 'fail', icon: i(AlertTriangle) },
}

const DECISION: Record<string, Style> = {
  FINAL: { tone: 'pass', icon: i(CheckCircle2) },
  PENDING_APPROVAL: { tone: 'warn', icon: i(Gavel) },
  APPROVED: { tone: 'pass', icon: i(CheckCircle2) },
  REJECTED: { tone: 'fail', icon: i(Undo2) },
  SUPERSEDED: { tone: 'muted', icon: i(Archive) },
}

const FLAG: Record<string, Style> = {
  OPEN: { tone: 'warn', icon: i(CircleDot) },
  CONFIRMED: { tone: 'fail', icon: i(ShieldAlert) },
  DISMISSED: { tone: 'muted', icon: i(Ban) },
}

const SIU: Record<string, Style> = {
  OPEN: { tone: 'warn', icon: i(CircleDot) },
  INVESTIGATING: { tone: 'info', icon: i(Search) },
  CONFIRMED_FRAUD: { tone: 'fail', icon: i(ShieldAlert) },
  CONFIRMED_LEAKAGE: { tone: 'fail', icon: i(AlertTriangle) },
  CLEARED: { tone: 'pass', icon: i(ShieldCheck) },
}

const CONFIG: Record<string, Style> = {
  DRAFT: { tone: 'warn', icon: i(PencilLine) },
  PUBLISHED: { tone: 'pass', icon: i(CheckCircle2) },
  ARCHIVED: { tone: 'muted', icon: i(Archive) },
}

const MESSAGE: Record<string, Style> = {
  DRAFT: { tone: 'warn', icon: i(PencilLine) },
  SENT: { tone: 'pass', icon: i(Send) },
  DISCARDED: { tone: 'muted', icon: i(Ban) },
}

const SURVEY: Record<string, Style> = {
  ASSIGNED: { tone: 'info', icon: i(Clock) },
  COMPLETED: { tone: 'pass', icon: i(CheckCircle2) },
  CANCELLED: { tone: 'muted', icon: i(Ban) },
}

const PIPELINE: Record<string, Style> = {
  IDLE: { tone: 'muted', icon: i(CircleDashed) },
  QUEUED: { tone: 'info', icon: i(Clock) },
  RUNNING: { tone: 'info', icon: i(Loader2) },
  DONE: { tone: 'pass', icon: i(CheckCircle2) },
  FAILED: { tone: 'fail', icon: i(XCircle) },
}

const DELIVERY: Record<string, Style> = {
  PENDING: { tone: 'info', icon: i(Clock) },
  DELIVERED: { tone: 'pass', icon: i(CheckCircle2) },
  RETRYING: { tone: 'warn', icon: i(RotateCcw) },
  CANCELLED: { tone: 'muted', icon: i(Ban) },
  FAILED: { tone: 'fail', icon: i(XCircle) },
}

const FINDING: Record<string, Style> = {
  ACTIVE: { tone: 'pass', icon: i(CheckCircle2) },
  REJECTED: { tone: 'muted', icon: i(Ban) },
}

export type StatusKind =
  | 'claim'
  | 'recommendation'
  | 'check'
  | 'checklist'
  | 'field'
  | 'severity'
  | 'damageSeverity'
  | 'decision'
  | 'flag'
  | 'siu'
  | 'config'
  | 'message'
  | 'survey'
  | 'pipeline'
  | 'delivery'
  | 'finding'

const KINDS: Record<StatusKind, { styles: Record<string, Style>; group: CodeGroup | null }> = {
  claim: { styles: CLAIM, group: null },
  recommendation: { styles: RECOMMENDATION, group: null },
  check: { styles: CHECK, group: 'checkStatus' },
  checklist: { styles: CHECKLIST, group: 'checklistStatus' },
  field: { styles: FIELD, group: 'fieldStatus' },
  severity: { styles: SEVERITY, group: 'severity' },
  damageSeverity: { styles: DAMAGE_SEVERITY, group: 'damageSeverity' },
  decision: { styles: DECISION, group: 'decisionStatus' },
  flag: { styles: FLAG, group: 'flagStatus' },
  siu: { styles: SIU, group: 'siuStatus' },
  config: { styles: CONFIG, group: 'configStatus' },
  message: { styles: MESSAGE, group: 'messageStatus' },
  survey: { styles: SURVEY, group: 'surveyStatus' },
  pipeline: { styles: PIPELINE, group: 'pipelineStatus' },
  delivery: { styles: DELIVERY, group: 'deliveryStatus' },
  finding: { styles: FINDING, group: 'findingStatus' },
}

export function statusTone(kind: StatusKind, value: string | null | undefined): Tone {
  return (value && KINDS[kind].styles[value]?.tone) || 'neutral'
}

export function statusIcon(kind: StatusKind, value: string | null | undefined): ReactNode {
  return (value && KINDS[kind].styles[value]?.icon) || i(CircleDot)
}

export interface StatusBadgeProps {
  kind: StatusKind
  value: string | null | undefined
  /** API label (claim statuses, recommendation titles). Falls back to the local code label. */
  label?: Bi | null
  className?: string
}

export function StatusBadge({ kind, value, label, className }: StatusBadgeProps) {
  const { L, c, t } = useI18n()
  if (!value) return null
  const entry = KINDS[kind]
  const text = label ? L(label) : entry.group ? c(entry.group, value) : humanize(value)
  return (
    <Badge tone={statusTone(kind, value)} icon={statusIcon(kind, value)} className={className} title={kind === 'claim' ? `${t('common.status')}: ${text}` : undefined}>
      {text}
    </Badge>
  )
}
