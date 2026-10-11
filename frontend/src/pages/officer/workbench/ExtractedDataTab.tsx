import { Check, Crosshair, KeyRound, Pencil, X } from 'lucide-react'
import { useState } from 'react'
import { useReviewField } from '../../../api/hooks'
import type { ClaimDocument, ExtractedField, LineItem } from '../../../api/types'
import { Badge } from '../../../components/Badge'
import { Button, IconButton } from '../../../components/Button'
import { ConfidenceBar } from '../../../components/ConfidenceBar'
import { Callout, EmptyState } from '../../../components/Feedback'
import { Money } from '../../../components/MoneyRange'
import { StatusBadge } from '../../../components/StatusBadge'
import { Table, Td, Th, THead } from '../../../components/Table'
import { useToast } from '../../../components/Toast'
import { hasCodeLabel, useI18n, type I18n, type Lang } from '../../../i18n'
import { formatConfidence, formatDate, formatIDR, formatNumber } from '../../../lib/format'
import { useWorkbench } from './context'

const MONEY_FIELDS = new Set(['subtotal', 'discount', 'tax', 'total', 'amount', 'sum_insured', 'deductible'])
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/
const PHOTO_TYPES = new Set(['DAMAGE_PHOTO', 'SCENE_PHOTO'])

/** Field label in the UI language; falls back to local labels when the API only echoes the field name. */
export function fieldLabel(field: ExtractedField, L: I18n['L'], c: I18n['c']): string {
  if (field.label.id === field.field_name && hasCodeLabel('fieldName', field.field_name)) return c('fieldName', field.field_name)
  return L(field.label)
}

export function displayValue(field: ExtractedField, lang: Lang, yes: string, no: string): string {
  const v = field.value
  if (v === null || v === undefined || v === '') return '—'
  if (Array.isArray(v)) return v.map((x) => (typeof x === 'object' ? JSON.stringify(x) : String(x))).join(', ')
  // Years, engine cc and identifiers must not get thousands separators; only money is grouped.
  if (typeof v === 'number') return MONEY_FIELDS.has(field.field_name) ? formatIDR(v, lang) : String(v)
  if (typeof v === 'boolean') return v ? yes : no
  if (typeof v === 'object') return JSON.stringify(v)
  if (typeof v === 'string' && DATE_RE.test(v)) return formatDate(v, lang)
  return String(v)
}

function editValue(field: ExtractedField): string {
  const v = field.value
  if (v === null || v === undefined) return ''
  if (Array.isArray(v)) return v.map(String).join(', ')
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

/** Extracted data per document with inline accept / correct (CL-FR-21/23) and estimate / invoice line items. */
export function ExtractedDataTab() {
  const { claim } = useWorkbench()
  const { t } = useI18n()
  const docs = claim.documents.filter((d) => !PHOTO_TYPES.has(d.doc_type) && d.fields.length > 0)
  const linesCheck = claim.checks.find((c) => c.code === 'ESTIMATE_LINES_NOT_VISIBLE')
  const hiddenLines = new Set(Array.isArray(linesCheck?.params.lines) ? (linesCheck?.params.lines as number[]) : [])
  const hiddenDocType = typeof linesCheck?.params.doc_type === 'string' ? linesCheck.params.doc_type : null

  if (!docs.length) return <EmptyState title={t('ext.empty')} />
  return (
    <div className="space-y-5">
      {docs.map((doc) => (
        <DocumentFields key={doc.id} doc={doc} hiddenLines={doc.doc_type === hiddenDocType ? hiddenLines : new Set()} />
      ))}
    </div>
  )
}

function DocumentFields({ doc, hiddenLines }: { doc: ClaimDocument; hiddenLines: Set<number> }) {
  const { t, L, lang } = useI18n()
  const { meta } = useWorkbench()
  const lineItems = doc.fields.find((f) => f.field_name === 'line_items')
  const fields = doc.fields.filter((f) => f.field_name !== 'line_items').sort((a, b) => Number(b.is_key_field) - Number(a.is_key_field))
  const items = Array.isArray(lineItems?.value) ? (lineItems.value as LineItem[]) : []
  return (
    <section aria-labelledby={`doc-${doc.id}`} className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id={`doc-${doc.id}`} className="text-sm font-semibold text-slate-900">
          {doc.label ? L(doc.label) : L(meta?.doc_types[doc.doc_type], doc.doc_type)}
          {doc.status === 'DUPLICATE' ? <Badge tone="warn" className="ml-2">{t('ev.duplicate')}</Badge> : null}
        </h3>
        <span className="text-xs text-slate-500">
          {t('ext.pages', { n: doc.page_ids.length })} · {t('rec.confidence')} {formatConfidence(doc.classification_confidence)}
        </span>
      </div>
      <Table caption={doc.label ? L(doc.label) : doc.doc_type}>
        <THead>
          <tr>
            <Th>{t('ext.col.field')}</Th>
            <Th>{t('ext.col.value')}</Th>
            <Th>
              {t('ext.col.confidence')} / {t('common.status')}
            </Th>
            <Th align="right">
              <span className="sr-only">{t('common.actions')}</span>
            </Th>
          </tr>
        </THead>
        <tbody>
          {fields.map((field) => (
            <FieldRow key={field.id} field={field} />
          ))}
        </tbody>
      </Table>
      {items.length ? <LineItemsTable items={items} hiddenLines={hiddenLines} docLabel={doc.label ? L(doc.label) : doc.doc_type} lang={lang} /> : null}
    </section>
  )
}

function FieldRow({ field }: { field: ExtractedField }) {
  const { t, L, c, lang } = useI18n()
  const toast = useToast()
  const { claim, canReview, closed, focusField } = useWorkbench()
  const review = useReviewField(claim.id)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [note, setNote] = useState('')
  const label = fieldLabel(field, L, c)
  const empty = field.value === null || field.value === undefined || field.value === '' || (Array.isArray(field.value) && field.value.length === 0)
  const invalid = field.validation && field.validation.valid === false
  const locatable = !!field.page_id

  async function accept() {
    try {
      await review.mutateAsync({ fieldId: field.id, action: 'accept' })
      toast.success(t('ext.accepted', { field: label }))
    } catch (error) {
      toast.error(error)
    }
  }

  async function saveCorrection() {
    try {
      await review.mutateAsync({ fieldId: field.id, action: 'correct', value: draft.trim() === '' ? null : draft.trim(), note: note.trim() || undefined })
      toast.success(t('ext.corrected', { field: label }))
      setEditing(false)
    } catch (error) {
      toast.error(error)
    }
  }

  return (
    <tr className="hover:bg-slate-50">
      <Td className="w-32 min-w-28">
        <div className="flex items-start gap-1.5">
          {field.is_key_field ? (
            <span title={t('ext.keyField')} className="mt-0.5 text-warn-600">
              <KeyRound className="size-3.5" aria-hidden="true" />
              <span className="sr-only">{t('ext.keyField')}</span>
            </span>
          ) : null}
          {locatable ? (
            <button type="button" onClick={() => focusField(field)} className="text-left font-medium text-slate-900 underline-offset-2 hover:text-accent-800 hover:underline" aria-label={t('ext.locate', { field: label })}>
              {label}
            </button>
          ) : (
            <span className="font-medium text-slate-900">{label}</span>
          )}
        </div>
      </Td>
      <Td className="min-w-36">
        {editing ? (
          <form
            className="space-y-1.5"
            onSubmit={(e) => {
              e.preventDefault()
              void saveCorrection()
            }}
          >
            <label className="sr-only" htmlFor={`fv-${field.id}`}>
              {t('ext.newValue', { field: label })}
            </label>
            <input id={`fv-${field.id}`} className="form-input py-1 text-sm" value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
            <label className="sr-only" htmlFor={`fn-${field.id}`}>
              {t('common.notes')}
            </label>
            <input id={`fn-${field.id}`} className="form-input py-1 text-xs" value={note} placeholder={t('common.notes')} onChange={(e) => setNote(e.target.value)} />
            <div className="flex gap-1.5">
              <Button size="sm" type="submit" variant="primary" loading={review.isPending}>
                {t('ext.saveCorrection')}
              </Button>
              <Button size="sm" onClick={() => setEditing(false)} disabled={review.isPending}>
                {t('common.cancel')}
              </Button>
            </div>
          </form>
        ) : (
          <div>
            <span className={`break-words ${empty ? 'text-slate-400' : 'text-slate-900'}`}>{displayValue(field, lang, t('common.yes'), t('common.no'))}</span>
            {field.raw_text && field.raw_text !== String(field.value ?? '') ? <p className="mt-0.5 truncate text-xs text-slate-500" title={field.raw_text}>{field.raw_text}</p> : null}
            {invalid ? <p className="mt-0.5 text-xs text-fail-700">{t('ext.invalid', { codes: (field.validation?.codes ?? []).join(', ') || '—' })}</p> : null}
          </div>
        )}
      </Td>
      <Td className="w-32">
        <div className="flex flex-col items-start gap-1">
          <ConfidenceBar value={field.confidence} label={t('ext.col.confidence')} />
          <StatusBadge kind="field" value={field.status} />
        </div>
      </Td>
      <Td align="right" className="w-24 px-1">
        <div className="flex justify-end gap-0.5">
          {locatable ? <IconButton label={t('ext.locate', { field: label })} icon={<Crosshair className="size-4" aria-hidden="true" />} onClick={() => focusField(field)} /> : null}
          {canReview && !closed && !editing ? (
            <>
              <IconButton
                label={t('ext.accept', { field: label })}
                icon={<Check className="size-4 text-pass-700" aria-hidden="true" />}
                onClick={accept}
                disabled={empty || field.status === 'ACCEPTED'}
                loading={review.isPending && review.variables?.action === 'accept'}
              />
              <IconButton
                label={t('ext.correct', { field: label })}
                icon={<Pencil className="size-4" aria-hidden="true" />}
                onClick={() => {
                  setDraft(editValue(field))
                  setNote('')
                  setEditing(true)
                }}
              />
            </>
          ) : null}
          {editing ? <IconButton label={t('common.cancel')} icon={<X className="size-4" aria-hidden="true" />} onClick={() => setEditing(false)} /> : null}
        </div>
      </Td>
    </tr>
  )
}

function LineItemsTable({ items, hiddenLines, docLabel, lang }: { items: LineItem[]; hiddenLines: Set<number>; docLabel: string; lang: Lang }) {
  const { t, c } = useI18n()
  const { focusBox } = useWorkbench()
  return (
    <div className="space-y-2">
      <h4 className="text-xs font-semibold tracking-wide text-slate-600 uppercase">
        {t('ext.lineItems')} — {docLabel}
      </h4>
      {hiddenLines.size ? <Callout tone="warn">{t('ext.linesNotVisible', { lines: [...hiddenLines].join(', ') })}</Callout> : null}
      <Table caption={`${t('ext.lineItems')} — ${docLabel}`}>
        <THead>
          <tr>
            <Th>{t('ext.col.line')}</Th>
            <Th>{t('ext.col.description')}</Th>
            <Th>{t('ext.col.kind')}</Th>
            <Th align="right">{t('ext.col.qty')}</Th>
            <Th align="right">{t('ext.col.unitPrice')}</Th>
            <Th align="right">{t('ext.col.total')}</Th>
          </tr>
        </THead>
        <tbody>
          {items.map((item) => {
            const flagged = hiddenLines.has(item.line)
            return (
              <tr key={`${item.line}-${item.description}`} className={flagged ? 'bg-warn-50' : 'hover:bg-slate-50'}>
                <Td className="tabular">{item.line}</Td>
                <Td>
                  {item.page_id ? (
                    <button
                      type="button"
                      className="text-left underline-offset-2 hover:text-accent-800 hover:underline"
                      onClick={() => item.page_id && focusBox(item.page_id, item.bbox, `${docLabel} · ${t('ext.col.line')} ${item.line}`)}
                      aria-label={t('ext.locateLine', { line: item.line })}
                    >
                      {item.description}
                    </button>
                  ) : (
                    item.description
                  )}
                  {flagged ? (
                    <div className="mt-0.5">
                      <Badge tone="warn">{t('ext.lineNotVisible')}</Badge>
                    </div>
                  ) : null}
                </Td>
                <Td>{c('lineKind', item.kind)}</Td>
                <Td align="right">{formatNumber(item.qty, lang)}</Td>
                <Td align="right">{item.unit_price !== null ? <Money value={item.unit_price} /> : '—'}</Td>
                <Td align="right" className="font-medium">
                  <Money value={item.total} />
                </Td>
              </tr>
            )
          })}
        </tbody>
      </Table>
    </div>
  )
}
