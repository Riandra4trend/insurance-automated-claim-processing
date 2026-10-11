import { createContext, useContext } from 'react'
import type { BBox, ClaimDetail, EvidenceItem, ExtractedField, Meta, User } from '../../../api/types'

export const DECIDABLE = new Set(['TRIAGED', 'IN_REVIEW', 'AWAITING_DOCUMENTS', 'INFO_REQUESTED', 'REFERRED_TO_SIU'])
export const FINAL = new Set(['APPROVED', 'DECLINED', 'WITHDRAWN', 'CLOSED'])

export interface WorkbenchApi {
  claim: ClaimDetail
  meta: Meta | undefined
  user: User
  /** officer / supervisor / committee */
  canDecide: boolean
  /** may accept / correct fields, reclassify pages, reveal PII (officer, supervisor, committee, SIU, admin) */
  canReview: boolean
  /** may add / reject damage findings (officer, supervisor, surveyor) */
  canEditDamage: boolean
  closed: boolean
  /** Select the field's page and highlight its box (CL-FR-21). */
  focusField: (field: ExtractedField) => void
  /** Select a page and highlight a box on it. */
  focusBox: (pageId: string, bbox: BBox | null, label: string) => void
  /** Open the evidence behind a check / reason / flag (page + box, or a document's first page). */
  showEvidence: (items: EvidenceItem[], label: string) => void
}

export const WorkbenchContext = createContext<WorkbenchApi | null>(null)

export function useWorkbench(): WorkbenchApi {
  const ctx = useContext(WorkbenchContext)
  if (!ctx) throw new Error('useWorkbench must be used inside the workbench')
  return ctx
}
