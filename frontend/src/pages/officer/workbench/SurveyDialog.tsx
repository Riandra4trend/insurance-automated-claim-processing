import { useState, type FormEvent } from 'react'
import { useCreateSurvey, useSurveyors } from '../../../api/hooks'
import { Button } from '../../../components/Button'
import { Dialog } from '../../../components/Dialog'
import { Callout, MutationError } from '../../../components/Feedback'
import { SelectField, TextField } from '../../../components/Field'
import { useToast } from '../../../components/Toast'
import { useI18n } from '../../../i18n'
import { formatDateTime } from '../../../lib/format'
import { useWorkbench } from './context'

const REASONS = ['LOW_DAMAGE_CONFIDENCE', 'HIGH_VALUE', 'TOTAL_LOSS_CHECK', 'ESTIMATE_DISPUTE', 'SUSPECTED_FRAUD', 'OTHER']

/**
 * Surveyor assignment (CL-FR-83). Choose a surveyor or leave it empty: the backend then assigns the least-loaded one.
 */
export function SurveyDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useI18n()
  const [pending, setPending] = useState(false)
  return (
    <Dialog open={open} onClose={onClose} title={t('sv.title')} dismissible={!pending}>
      <SurveyForm onDone={onClose} onPendingChange={setPending} />
    </Dialog>
  )
}

function SurveyForm({ onDone, onPendingChange }: { onDone: () => void; onPendingChange: (pending: boolean) => void }) {
  const { claim } = useWorkbench()
  const { t, c, lang } = useI18n()
  const toast = useToast()
  const surveyors = useSurveyors()
  const create = useCreateSurvey(claim.id)
  const [surveyorId, setSurveyorId] = useState('')
  const [reason, setReason] = useState('LOW_DAMAGE_CONFIDENCE')
  const [dueHours, setDueHours] = useState('48')
  const hours = Number(dueHours)
  const hoursValid = Number.isInteger(hours) && hours >= 1 && hours <= 720
  const listAvailable = !!surveyors.data && !surveyors.error

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!hoursValid) return
    onPendingChange(true)
    try {
      const result = await create.mutateAsync({ surveyor_user_id: surveyorId || null, reason, due_hours: hours })
      toast.success(t('sv.assigned', { date: formatDateTime(result.due_at, lang) }))
      onDone()
    } catch {
      /* MutationError */
    } finally {
      onPendingChange(false)
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {listAvailable ? (
        <SelectField
          label={t('sv.surveyor')}
          value={surveyorId}
          onChange={(e) => setSurveyorId(e.target.value)}
          options={(surveyors.data?.items ?? []).map((u) => ({ value: u.id, label: `${u.full_name} · ${u.open_surveys}` }))}
          placeholder={t('sv.auto')}
        />
      ) : surveyors.isLoading ? null : (
        <Callout tone="info">{t('sv.autoOnly')}</Callout>
      )}
      <SelectField label={t('sv.reason')} value={reason} onChange={(e) => setReason(e.target.value)} options={REASONS.map((r) => ({ value: r, label: c('surveyReason', r) }))} />
      <TextField label={t('sv.due')} type="number" min={1} max={720} value={dueHours} onChange={(e) => setDueHours(e.target.value)} error={!hoursValid ? '1–720' : null} />
      <MutationError error={create.error} />
      <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
        <Button onClick={onDone} disabled={create.isPending}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary" loading={create.isPending} disabled={!hoursValid}>
          {t('sv.submit')}
        </Button>
      </div>
    </form>
  )
}
