import { Crosshair } from 'lucide-react'
import type { EvidenceItem } from '../../../api/types'
import { useI18n } from '../../../i18n'
import { useWorkbench } from './context'

/** "Show evidence" for a check, reason or flag; hidden when nothing is linked. */
export function EvidenceButton({ evidence, label }: { evidence: EvidenceItem[] | null | undefined; label: string }) {
  const { t } = useI18n()
  const { showEvidence } = useWorkbench()
  const usable = (evidence ?? []).filter((e) => e.page_id || e.document_id)
  if (!usable.length) return null
  return (
    <button
      type="button"
      onClick={() => showEvidence(usable, label)}
      className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-700 hover:border-accent-300 hover:bg-accent-50 hover:text-accent-800"
    >
      <Crosshair className="size-3.5" aria-hidden="true" />
      {t('rec.showEvidence')}
      <span className="sr-only">: {label}</span>
    </button>
  )
}
