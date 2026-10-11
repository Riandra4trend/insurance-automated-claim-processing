import { Ban, Crosshair, Plus, RotateCcw } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useAddDamage, usePatchDamage } from '../../../api/hooks'
import type { DamageFinding, DamageSeverity, PageView, RepairAction } from '../../../api/types'
import { Button } from '../../../components/Button'
import { ConfidenceBar } from '../../../components/ConfidenceBar'
import { EmptyState, MutationError } from '../../../components/Feedback'
import { SelectField, TextField } from '../../../components/Field'
import { StatusBadge } from '../../../components/StatusBadge'
import { useToast } from '../../../components/Toast'
import { useI18n } from '../../../i18n'
import { useWorkbench } from './context'

export function photoLabel(page: PageView, index: number, c: (group: 'viewpoint', code: string | null | undefined) => string, pageWord: string): string {
  return `${index + 1}. ${page.viewpoint ? c('viewpoint', page.viewpoint) : pageWord}`
}

/** Damage findings (CL-FR-31/32): reject / restore model findings and add findings on a photo. */
export function DamageTab() {
  const { claim, canEditDamage, closed, focusBox, meta } = useWorkbench()
  const { t, L, c } = useI18n()
  const toast = useToast()
  const patch = usePatchDamage(claim.id)
  const photos = claim.pages.filter((p) => p.is_photo)
  const photoIndex = new Map(photos.map((p, i) => [p.id, i]))
  const findings = [...claim.damage_findings].sort((a, b) => Number(a.status === 'REJECTED') - Number(b.status === 'REJECTED'))
  const rejected = findings.filter((f) => f.status === 'REJECTED').length

  async function setStatus(finding: DamageFinding, status: 'ACTIVE' | 'REJECTED') {
    try {
      await patch.mutateAsync({ findingId: finding.id, patch: { status } })
      toast.success(t('dmg.updated'))
    } catch (error) {
      toast.error(error)
    }
  }

  return (
    <div className="space-y-5">
      {findings.length === 0 ? (
        <EmptyState title={t('dmg.empty')} />
      ) : (
        <>
          {rejected ? <p className="text-xs text-slate-500">{t('dmg.rejectedCount', { n: rejected })}</p> : null}
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white" aria-label={t('tab.damage')}>
            {findings.map((finding) => {
              const page = finding.page_id ? photos.find((p) => p.id === finding.page_id) : undefined
              const label = `${L(finding.part_label)} · ${L(finding.damage_label)}`
              const isRejected = finding.status === 'REJECTED'
              return (
                <li key={finding.id} className={`flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5 ${isRejected ? 'bg-slate-50 text-slate-500' : ''}`}>
                  <div className="min-w-32 flex-1">
                    <p className={`font-medium ${isRejected ? 'line-through' : 'text-slate-900'}`}>{L(finding.part_label)}</p>
                    <p className="text-xs text-slate-600">
                      {L(finding.damage_label)} · {c('damageSource', finding.source)}
                    </p>
                  </div>
                  <div className="flex w-32 flex-wrap items-center gap-1.5 text-xs">
                    {isRejected ? <StatusBadge kind="finding" value={finding.status} /> : <StatusBadge kind="damageSeverity" value={finding.severity} />}
                    <span>{c('repairAction', finding.repair_action)}</span>
                  </div>
                  <ConfidenceBar value={finding.confidence} label={t('ext.col.confidence')} />
                  {page && finding.page_id ? (
                    <button
                      type="button"
                      onClick={() => focusBox(page.id, finding.bbox, label)}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-accent-50"
                      aria-label={`${t('dmg.showOnPhoto')}: ${label}`}
                      title={t('dmg.showOnPhoto')}
                    >
                      <Crosshair className="size-3.5" aria-hidden="true" />
                      {photoLabel(page, photoIndex.get(page.id) ?? 0, c, t('ev.page', { n: page.page_index + 1 }))}
                    </button>
                  ) : (
                    <span className="text-xs text-slate-400">{t('dmg.noPhoto')}</span>
                  )}
                  {canEditDamage && !closed ? (
                    <div className="ml-auto">
                      {isRejected ? (
                        <Button size="sm" icon={<RotateCcw className="size-3.5" aria-hidden="true" />} onClick={() => setStatus(finding, 'ACTIVE')} loading={patch.isPending && patch.variables?.findingId === finding.id}>
                          {t('dmg.restore')}
                        </Button>
                      ) : (
                        <Button size="sm" icon={<Ban className="size-3.5" aria-hidden="true" />} onClick={() => setStatus(finding, 'REJECTED')} loading={patch.isPending && patch.variables?.findingId === finding.id}>
                          {t('dmg.reject')}
                        </Button>
                      )}
                    </div>
                  ) : null}
                </li>
              )
            })}
          </ul>
        </>
      )}
      {canEditDamage && !closed ? <AddFindingForm photos={photos} partOptions={meta?.parts ?? {}} /> : null}
    </div>
  )
}

function AddFindingForm({ photos, partOptions }: { photos: PageView[]; partOptions: Record<string, { label: { id: string; en: string } }> }) {
  const { claim, meta } = useWorkbench()
  const { t, L, c } = useI18n()
  const toast = useToast()
  const add = useAddDamage(claim.id)
  const [open, setOpen] = useState(false)
  const [pageId, setPageId] = useState('')
  const [part, setPart] = useState('')
  const [damageType, setDamageType] = useState('')
  const [severity, setSeverity] = useState('')
  const [action, setAction] = useState('')
  const [note, setNote] = useState('')
  const [touched, setTouched] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (!part || !damageType) return
    try {
      await add.mutateAsync({
        part,
        damage_type: damageType,
        page_id: pageId || undefined,
        severity: (severity || undefined) as DamageSeverity | undefined,
        repair_action: (action || undefined) as RepairAction | undefined,
        note: note.trim() || undefined,
      })
      toast.success(t('dmg.added'))
      setPart('')
      setDamageType('')
      setSeverity('')
      setAction('')
      setNote('')
      setTouched(false)
    } catch {
      /* MutationError */
    }
  }

  if (!open) {
    return (
      <Button icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setOpen(true)}>
        {t('dmg.add')}
      </Button>
    )
  }

  const parts = Object.entries(partOptions)
    .map(([code, info]) => ({ value: code, label: L(info.label) }))
    .sort((a, b) => a.label.localeCompare(b.label))
  const types = Object.entries(meta?.damage_types ?? {}).map(([code, label]) => ({ value: code, label: L(label) }))

  return (
    <form onSubmit={onSubmit} className="space-y-3 rounded-lg border border-slate-200 bg-white p-4" noValidate>
      <h3 className="text-sm font-semibold text-slate-900">{t('dmg.add')}</h3>
      {photos.length === 0 ? <p className="text-xs text-slate-500">{t('dmg.noPhotos')}</p> : null}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <SelectField
          label={t('dmg.photo')}
          value={pageId}
          onChange={(e) => setPageId(e.target.value)}
          options={photos.map((p, i) => ({ value: p.id, label: photoLabel(p, i, c, t('ev.page', { n: p.page_index + 1 })) }))}
          placeholder={t('dmg.noPhoto')}
          optional
        />
        <SelectField label={t('dmg.part')} value={part} onChange={(e) => setPart(e.target.value)} options={parts} placeholder={t('common.select')} required error={touched && !part ? t('common.fieldRequired') : null} />
        <SelectField label={t('dmg.type')} value={damageType} onChange={(e) => setDamageType(e.target.value)} options={types} placeholder={t('common.select')} required error={touched && !damageType ? t('common.fieldRequired') : null} />
        <SelectField
          label={t('dmg.severity')}
          value={severity}
          onChange={(e) => setSeverity(e.target.value)}
          options={['MINOR', 'MODERATE', 'SEVERE'].map((s) => ({ value: s, label: c('damageSeverity', s) }))}
          placeholder={t('dmg.auto')}
        />
        <SelectField
          label={t('dmg.action')}
          value={action}
          onChange={(e) => setAction(e.target.value)}
          options={['REPAINT', 'REPAIR', 'REPLACE'].map((s) => ({ value: s, label: c('repairAction', s) }))}
          placeholder={t('dmg.auto')}
        />
        <TextField label={t('dmg.note')} value={note} onChange={(e) => setNote(e.target.value)} optional maxLength={1000} />
      </div>
      <MutationError error={add.error} />
      <div className="flex gap-2">
        <Button type="submit" variant="primary" loading={add.isPending}>
          {t('dmg.add')}
        </Button>
        <Button onClick={() => setOpen(false)} disabled={add.isPending}>
          {t('common.cancel')}
        </Button>
      </div>
    </form>
  )
}
