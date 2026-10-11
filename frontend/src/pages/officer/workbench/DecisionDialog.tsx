import { Plus, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useDecide, useMyAuthority } from '../../../api/hooks'
import type { Bi, DecisionType } from '../../../api/types'
import { Button } from '../../../components/Button'
import { Dialog } from '../../../components/Dialog'
import { Callout, MutationError } from '../../../components/Feedback'
import { AmountField, CheckboxField, Fieldset, SelectField, TextareaField } from '../../../components/Field'
import { StatusBadge } from '../../../components/StatusBadge'
import { useToast } from '../../../components/Toast'
import { useI18n } from '../../../i18n'
import { formatIDR, formatRange } from '../../../lib/format'
import { useWorkbench } from './context'

export const DECISION_TYPES: DecisionType[] = ['APPROVE', 'DECLINE', 'REQUEST_INFO', 'REFER_TO_INVESTIGATION', 'ESCALATE']

export function DecisionDialog({ open, onClose, initialType }: { open: boolean; onClose: () => void; initialType: DecisionType }) {
  const { claim } = useWorkbench()
  const { t } = useI18n()
  const [pending, setPending] = useState(false)
  return (
    <Dialog open={open} onClose={onClose} title={t('dec.title', { number: claim.claim_number })} size="lg" dismissible={!pending}>
      <DecisionForm initialType={initialType} onDone={onClose} onPendingChange={setPending} />
    </Dialog>
  )
}

function DecisionForm({ initialType, onDone, onPendingChange }: { initialType: DecisionType; onDone: () => void; onPendingChange: (pending: boolean) => void }) {
  const { claim, meta, user } = useWorkbench()
  const { t, c, L, lang } = useI18n()
  const toast = useToast()
  const decide = useDecide(claim.id)
  const authority = useMyAuthority(user)
  const rec = claim.recommendation && !claim.recommendation.hidden ? claim.recommendation : null
  const suggested = rec?.net_payable_high ?? claim.net_payable_high ?? null
  const [type, setType] = useState<DecisionType>(initialType)
  const [reason, setReason] = useState('')
  const [notes, setNotes] = useState('')
  const [amount, setAmount] = useState<number | null>(suggested)
  const [checked, setChecked] = useState<Set<string>>(new Set())
  const [custom, setCustom] = useState<string[]>([])
  const [customDraft, setCustomDraft] = useState('')
  const [touched, setTouched] = useState(false)

  const reasons = Object.entries(meta?.decision_reasons ?? {})
    .filter(([, r]) => r.types.includes(type))
    .map(([code, r]) => ({ value: code, label: L(r.label) }))
  const checklistItems = (claim.checklist?.items ?? []).filter((i) => (i.status === 'MISSING' && i.required) || i.status === 'NEEDS_RETAKE')
  // checklist items keep both languages ({id, en}) so the customer message reads naturally in either
  const requestedItems: Array<string | Bi> = [...checklistItems.filter((i) => checked.has(i.key)).map((i) => i.label), ...custom]

  const errors: string[] = []
  if (!reason) errors.push(`${t('dec.reason')}: ${t('common.fieldRequired')}`)
  if (reason === 'OTHER' && !notes.trim()) errors.push(t('dec.notesRequired'))
  if (type === 'APPROVE' && (amount === null || amount < 0)) errors.push(t('dec.amountRequired'))
  if (type === 'REQUEST_INFO' && !requestedItems.length && !notes.trim()) errors.push(t('dec.itemsRequired'))

  function changeType(next: DecisionType) {
    setType(next)
    if (reason && !meta?.decision_reasons[reason]?.types.includes(next)) setReason('')
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (errors.length) return
    onPendingChange(true)
    try {
      const result = await decide.mutateAsync({
        decision_type: type,
        reason_code: reason,
        notes: notes.trim() || undefined,
        amount_approved: type === 'APPROVE' && amount !== null ? amount : undefined,
        requested_items: type === 'REQUEST_INFO' && requestedItems.length ? requestedItems : undefined,
      })
      if (result.decision.status === 'PENDING_APPROVAL') toast.info(t('dec.pending', { role: c('role', result.decision.required_approval_role) }))
      else toast.success(t('dec.final'))
      onDone()
    } catch {
      /* MutationError */
    } finally {
      onPendingChange(false)
    }
  }

  const above = type === 'APPROVE' && amount !== null && authority.known && !authority.unlimited && authority.limit !== null && amount > authority.limit

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {rec ? (
        <p className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
          {t('dec.recommendationIs', { title: '' })}
          <StatusBadge kind="recommendation" value={rec.status} label={rec.title} />
        </p>
      ) : null}

      <Fieldset legend={t('dec.type')}>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {DECISION_TYPES.map((dt) => (
            <label key={dt} className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm ${type === dt ? 'border-accent-600 bg-accent-50 font-medium text-accent-900' : 'border-slate-200 hover:border-slate-400'}`}>
              <input type="radio" name="decision-type" value={dt} checked={type === dt} onChange={() => changeType(dt)} className="size-4 accent-accent-700" />
              {c('decisionType', dt)}
            </label>
          ))}
        </div>
      </Fieldset>

      <SelectField label={t('dec.reason')} value={reason} onChange={(e) => setReason(e.target.value)} options={reasons} placeholder={t('common.select')} required error={touched && !reason ? t('common.fieldRequired') : null} />

      {type === 'APPROVE' ? (
        <div className="space-y-2">
          <AmountField
            label={t('dec.amount')}
            value={amount}
            onValueChange={setAmount}
            required
            hint={rec ? t('dec.amountHint', { range: formatRange(rec.net_payable_low, rec.net_payable_high, lang) }) : undefined}
            error={touched && amount === null ? t('dec.amountRequired') : null}
          />
          {above ? (
            <Callout tone="warn">{t('dec.aboveAuthority', { limit: formatIDR(authority.limit, lang) })}</Callout>
          ) : authority.known && authority.limit !== null && amount !== null ? (
            <Callout tone="pass">{t('dec.withinAuthority', { limit: formatIDR(authority.limit, lang) })}</Callout>
          ) : !authority.known ? (
            <Callout tone="info">{t('dec.authorityUnknown')}</Callout>
          ) : null}
        </div>
      ) : null}

      {type === 'DECLINE' ? <Callout tone="warn">{t('dec.declineFourEyes')}</Callout> : null}
      {type === 'ESCALATE' ? <Callout tone="info">{t('dec.escalateHint')}</Callout> : null}
      {type === 'REFER_TO_INVESTIGATION' ? <Callout tone="info">{t('dec.referHint')}</Callout> : null}

      {type === 'REQUEST_INFO' ? (
        <div className="space-y-3">
          <Callout tone="info">{t('dec.requestInfoHint')}</Callout>
          <Fieldset legend={t('dec.items')} hint={t('dec.itemsFromChecklist')}>
            {checklistItems.length ? (
              <div className="space-y-1.5">
                {checklistItems.map((item) => (
                  <CheckboxField
                    key={item.key}
                    label={
                      <span className="inline-flex flex-wrap items-center gap-1.5">
                        {L(item.label)} <StatusBadge kind="checklist" value={item.status} />
                      </span>
                    }
                    checked={checked.has(item.key)}
                    onChange={(e) =>
                      setChecked((set) => {
                        const next = new Set(set)
                        if (e.target.checked) next.add(item.key)
                        else next.delete(item.key)
                        return next
                      })
                    }
                  />
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-500">{t('dec.noChecklistItems')}</p>
            )}
          </Fieldset>
          <div>
            <label htmlFor="custom-item" className="form-label">
              {t('dec.itemsCustom')}
            </label>
            <div className="flex gap-2">
              <input
                id="custom-item"
                className="form-input"
                value={customDraft}
                placeholder={t('dec.itemPlaceholder')}
                onChange={(e) => setCustomDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    if (customDraft.trim()) {
                      setCustom((list) => [...list, customDraft.trim()])
                      setCustomDraft('')
                    }
                  }
                }}
              />
              <Button
                icon={<Plus className="size-4" aria-hidden="true" />}
                onClick={() => {
                  if (!customDraft.trim()) return
                  setCustom((list) => [...list, customDraft.trim()])
                  setCustomDraft('')
                }}
              >
                {t('dec.addItem')}
              </Button>
            </div>
            {custom.length ? (
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {custom.map((item, index) => (
                  <li key={`${item}-${index}`} className="inline-flex items-center gap-1 rounded-full bg-slate-100 py-0.5 pr-1 pl-2.5 text-xs text-slate-800">
                    {item}
                    <button type="button" className="rounded-full p-0.5 hover:bg-slate-200" aria-label={`${t('common.remove')} ${item}`} onClick={() => setCustom((list) => list.filter((_, i) => i !== index))}>
                      <X className="size-3" aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </div>
      ) : null}

      <TextareaField
        label={t('dec.notes')}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        rows={3}
        maxLength={4000}
        required={reason === 'OTHER'}
        optional={reason !== 'OTHER'}
        error={touched && reason === 'OTHER' && !notes.trim() ? t('dec.notesRequired') : null}
      />

      {touched && errors.length ? (
        <Callout tone="fail" role="alert">
          <ul className="list-disc pl-4">
            {errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </Callout>
      ) : null}
      <MutationError error={decide.error} />

      <div className="flex flex-wrap justify-end gap-2 border-t border-slate-200 pt-4">
        <Button onClick={onDone} disabled={decide.isPending}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant={type === 'DECLINE' ? 'danger' : 'primary'} loading={decide.isPending}>
          {t('dec.submit')}
        </Button>
      </div>
    </form>
  )
}
