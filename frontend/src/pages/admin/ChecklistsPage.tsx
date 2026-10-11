import { Plus, Save, Send, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useConfigs, useMeta } from '../../api/hooks'
import type { ChecklistConfig, ChecklistConfigItem } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button, IconButton } from '../../components/Button'
import { Card, CardBody, CardHeader } from '../../components/Card'
import { ConfirmDialog } from '../../components/Dialog'
import { ErrorState, MutationError, SkeletonCard } from '../../components/Feedback'
import { TextField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { StatusBadge } from '../../components/StatusBadge'
import { Tabs } from '../../components/Tabs'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { TestReportView, useVersionedConfig, ValidationErrors, VersionHistory } from './configEditor'

const EMPTY_ITEM: ChecklistConfigItem = { key: '', doc_type: 'OTHER', slot: null, required: false, blocking: false, min_count: 1, required_if: null }

/** Document checklist per claim type: key, document type, photo slot, required / blocking, min count, required-if. */
export function ChecklistsPage() {
  const { t, c } = useI18n()
  const configs = useConfigs('CHECKLIST')
  const keys = (configs.data?.items ?? []).map((k) => k.key)
  const [selected, setSelected] = useState<string | null>(null)
  const key = selected ?? (keys.includes('MOTOR_OD') ? 'MOTOR_OD' : keys[0])

  return (
    <>
      <PageHeader title={t('cla.title')} subtitle={t('cla.subtitle')} />
      {configs.error ? <ErrorState error={configs.error} onRetry={() => configs.refetch()} /> : null}
      {keys.length ? (
        <Tabs idPrefix="cl" label={t('claim.type')} value={key ?? ''} onChange={setSelected} items={keys.map((k) => ({ id: k, label: c('claimType', k) }))} className="mb-4" />
      ) : configs.isLoading ? (
        <SkeletonCard rows={6} />
      ) : null}
      {key ? (
        <div role="tabpanel" id={`cl-panel-${key}`} aria-labelledby={`cl-tab-${key}`}>
          <ChecklistEditor key={key} configKey={key} />
        </div>
      ) : null}
    </>
  )
}

function ChecklistEditor({ configKey }: { configKey: string }) {
  const { t, L } = useI18n()
  const toast = useToast()
  const meta = useMeta()
  const cfg = useVersionedConfig<ChecklistConfig>('CHECKLIST', configKey)
  const loaded = cfg.version.data
  const [items, setItems] = useState<ChecklistConfigItem[]>([])
  const [baseline, setBaseline] = useState('')
  const [notes, setNotes] = useState('')
  const [publishOpen, setPublishOpen] = useState(false)
  const loadedId = useRef<string | null>(null)

  useEffect(() => {
    if (!loaded || loadedId.current === loaded.id) return
    loadedId.current = loaded.id
    const copy = structuredClone(loaded.content.items ?? [])
    setItems(copy)
    setBaseline(JSON.stringify(copy))
    cfg.publish.reset()
  }, [loaded])

  if (cfg.versions.isLoading || (cfg.version.isLoading && !loaded)) return <SkeletonCard rows={8} />
  if (cfg.version.error) return <ErrorState error={cfg.version.error} onRetry={() => cfg.version.refetch()} />
  if (!loaded) return null

  const dirty = JSON.stringify(items) !== baseline
  const docTypes = Object.entries(meta.data?.doc_types ?? {}).map(([code, label]) => ({ value: code, label: L(label) }))
  const slots = Object.entries(meta.data?.photo_slots ?? {}).map(([code, slot]) => ({ value: code, label: L(slot.label) }))
  const update = (index: number, patch: Partial<ChecklistConfigItem>) => setItems((list) => list.map((item, i) => (i === index ? { ...item, ...patch } : item)))
  const duplicateKeys = new Set(items.map((i) => i.key).filter((k, i, arr) => k && arr.indexOf(k) !== i))
  const invalid = items.some((i) => !i.key.trim()) || duplicateKeys.size > 0

  async function saveDraft() {
    if (!loaded) return
    try {
      const created = await cfg.createDraft.mutateAsync({
        content: { ...loaded.content, items: items.map((i) => ({ ...i, key: i.key.trim(), required_if: i.required_if?.trim() || null })) },
        notes: notes.trim() || undefined,
      })
      setNotes('')
      loadedId.current = null
      cfg.select(created.version)
      toast.success(t('re.draftSaved', { v: created.version }))
    } catch {
      /* MutationError */
    }
  }

  const cell = 'rounded border border-slate-200 bg-white px-1.5 py-1 text-xs disabled:bg-slate-50'
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">{t('common.version', { v: loaded.version })}</span>
        <StatusBadge kind="config" value={loaded.status} />
        {cfg.published ? <span className="text-xs text-slate-500">{t('cla.publishedVersion', { v: cfg.published.version })}</span> : null}
        {dirty ? <Badge tone="warn">{t('re.unsaved')}</Badge> : null}
      </div>

      <Card>
        <CardBody className="space-y-3">
          <div className="relative overflow-x-auto rounded-lg border border-slate-200">
            <table className="min-w-full border-collapse text-left text-xs">
              <caption className="sr-only">{t('cla.title')}</caption>
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th scope="col" className="px-2 py-2">{t('cla.col.key')}</th>
                  <th scope="col" className="px-2 py-2">{t('cla.col.docType')}</th>
                  <th scope="col" className="px-2 py-2">{t('cla.col.slot')}</th>
                  <th scope="col" className="px-2 py-2 text-center">{t('cla.col.required')}</th>
                  <th scope="col" className="px-2 py-2 text-center">{t('cla.col.blocking')}</th>
                  <th scope="col" className="px-2 py-2">{t('cla.col.minCount')}</th>
                  <th scope="col" className="px-2 py-2">
                    {t('cla.col.requiredIf')}
                    <span className="block font-mono text-[10px] font-normal text-slate-500">claim.peril == "THEFT"</span>
                  </th>
                  <th scope="col" className="px-2 py-2">
                    <span className="sr-only">{t('common.actions')}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {items.map((item, index) => {
                  const label = item.key || `#${index + 1}`
                  return (
                    <tr key={index} className="border-t border-slate-100">
                      <td className="px-1 py-1">
                        <input
                          className={`${cell} w-40 font-mono ${!item.key.trim() || duplicateKeys.has(item.key) ? 'border-fail-500' : ''}`}
                          value={item.key}
                          onChange={(e) => update(index, { key: e.target.value })}
                          aria-label={`${t('cla.col.key')} ${index + 1}`}
                          aria-invalid={!item.key.trim() || duplicateKeys.has(item.key) || undefined}
                        />
                      </td>
                      <td className="px-1 py-1">
                        <select className={`${cell} w-44`} value={item.doc_type} onChange={(e) => update(index, { doc_type: e.target.value })} aria-label={`${t('cla.col.docType')} — ${label}`}>
                          {docTypes.map((o) => (
                            <option key={o.value} value={o.value}>
                              {o.label}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="px-1 py-1">
                        <select className={`${cell} w-40`} value={item.slot ?? ''} onChange={(e) => update(index, { slot: e.target.value || null })} aria-label={`${t('cla.col.slot')} — ${label}`}>
                          <option value="">{t('cla.noSlot')}</option>
                          {slots.map((o) => (
                            <option key={o.value} value={o.value}>
                              {o.label}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="px-1 py-1 text-center">
                        <input type="checkbox" className="size-4 accent-accent-700" checked={item.required} onChange={(e) => update(index, { required: e.target.checked })} aria-label={`${t('cla.col.required')} — ${label}`} />
                      </td>
                      <td className="px-1 py-1 text-center">
                        <input type="checkbox" className="size-4 accent-accent-700" checked={item.blocking} onChange={(e) => update(index, { blocking: e.target.checked })} aria-label={`${t('cla.col.blocking')} — ${label}`} />
                      </td>
                      <td className="px-1 py-1">
                        <input
                          type="number"
                          min={1}
                          className={`${cell} w-16`}
                          value={item.min_count}
                          onChange={(e) => update(index, { min_count: Math.max(1, Number(e.target.value) || 1) })}
                          aria-label={`${t('cla.col.minCount')} — ${label}`}
                        />
                      </td>
                      <td className="px-1 py-1">
                        <input
                          className={`${cell} w-72 font-mono`}
                          value={item.required_if ?? ''}
                          onChange={(e) => update(index, { required_if: e.target.value || null })}
                          aria-label={`${t('cla.col.requiredIf')} — ${label}`}
                          spellCheck={false}
                        />
                      </td>
                      <td className="px-1 py-1">
                        <IconButton label={t('cla.removeItem', { key: label })} icon={<Trash2 className="size-3.5 text-fail-700" aria-hidden="true" />} onClick={() => setItems((list) => list.filter((_, i) => i !== index))} />
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <Button icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setItems((list) => [...list, { ...EMPTY_ITEM }])}>
            {t('cla.addItem')}
          </Button>
        </CardBody>
      </Card>

      <Card>
        <CardBody className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <TextField label={t('re.versionNotes')} value={notes} onChange={(e) => setNotes(e.target.value)} optional containerClassName="min-w-60 flex-1" maxLength={2000} />
            <Button variant="primary" icon={<Save className="size-4" aria-hidden="true" />} onClick={saveDraft} loading={cfg.createDraft.isPending} disabled={!dirty || invalid}>
              {t('re.saveDraft')}
            </Button>
            <Button variant="success" icon={<Send className="size-4" aria-hidden="true" />} onClick={() => setPublishOpen(true)} disabled={dirty || loaded.status === 'PUBLISHED'}>
              {t('re.publish')}
            </Button>
          </div>
          {dirty ? <p className="text-xs text-warn-700">{t('re.dirty')}</p> : null}
          <MutationError error={cfg.createDraft.error} />
          <ValidationErrors error={cfg.publish.error} />
          {loaded.test_report?.errors?.length ? <ValidationErrors report={loaded.test_report} /> : null}
          <TestReportView report={loaded.test_report} />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t('re.history')} level={3} />
        <CardBody>
          <VersionHistory items={cfg.items} current={cfg.current} onLoad={(v) => cfg.select(v)} />
        </CardBody>
      </Card>

      <ConfirmDialog
        open={publishOpen}
        onClose={() => setPublishOpen(false)}
        title={t('re.publishTitle', { v: loaded.version })}
        confirmLabel={t('re.publish')}
        confirmVariant="success"
        onConfirm={async () => {
          try {
            await cfg.publish.mutateAsync(loaded.version)
            toast.success(t('re.published', { v: loaded.version }))
          } catch {
            /* listed on the page */
          }
        }}
      >
        <p>{t('re.publishBody')}</p>
      </ConfirmDialog>
    </div>
  )
}
