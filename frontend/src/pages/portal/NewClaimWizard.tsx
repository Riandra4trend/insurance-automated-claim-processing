import { ArrowLeft, ArrowRight, Car, CarFront, CheckCircle2, Crosshair, Loader2, Send, Users } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useClaimStatus, useCreateClaim, useMeta, usePatchClaim, useSubmitClaim } from '../../api/hooks'
import type { ClaimInput, ClaimType, CustomerStatus, PartyInput } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Badge } from '../../components/Badge'
import { Button, ButtonLink } from '../../components/Button'
import { Card, CardBody, CardHeader, KeyValue } from '../../components/Card'
import { ChecklistView } from '../../components/ChecklistView'
import { Callout, ErrorState, MutationError, SkeletonCard, Spinner } from '../../components/Feedback'
import { CheckboxField, SelectField, TextareaField, TextField } from '../../components/Field'
import { PageContainer, PageHeader } from '../../components/Layout'
import { StatusBadge } from '../../components/StatusBadge'
import { Stepper } from '../../components/Stepper'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { formatDate, todayIso } from '../../lib/format'

export type WizardMode = 'portal' | 'assisted'

interface DetailsForm {
  policy_number: string
  incident_date: string
  incident_time: string
  incident_location: string
  peril: string
  third_party_involved: boolean
  driver_name: string
  workshop_name: string
  narrative: string
  lat: number | null
  lon: number | null
  claimant_name: string
  claimant_nik: string
  claimant_phone: string
  claimant_email: string
  bank_name: string
  bank_account: string
  bank_account_holder: string
  synthetic: boolean
}

const EMPTY: DetailsForm = {
  policy_number: '',
  incident_date: '',
  incident_time: '',
  incident_location: '',
  peril: '',
  third_party_involved: false,
  driver_name: '',
  workshop_name: '',
  narrative: '',
  lat: null,
  lon: null,
  claimant_name: '',
  claimant_nik: '',
  claimant_phone: '',
  claimant_email: '',
  bank_name: '',
  bank_account: '',
  bank_account_holder: '',
  synthetic: false,
}

const TYPE_ICON: Record<string, ReactNode> = {
  MOTOR_OD: <Car className="size-6" aria-hidden="true" />,
  MOTOR_TL: <CarFront className="size-6" aria-hidden="true" />,
  MOTOR_TPL: <Users className="size-6" aria-hidden="true" />,
}

const blank = (v: string) => (v.trim() ? v.trim() : undefined)

function fromStatus(status: CustomerStatus): DetailsForm {
  return {
    ...EMPTY,
    policy_number: status.policy_number ?? '',
    incident_date: status.incident_date ?? '',
    incident_time: status.incident_time ?? '',
    incident_location: status.incident_location ?? '',
    peril: status.peril ?? '',
    third_party_involved: status.third_party_involved,
    driver_name: status.driver_name ?? '',
    workshop_name: status.workshop_name ?? '',
    narrative: status.narrative ?? '',
  }
}

/**
 * Four-step claim filing: (1) claim type, (2) incident details -> POST /claims creates a DRAFT, (3) document
 * checklist with live status while files are checked, (4) review & submit. Officer-assisted intake ("assisted")
 * adds the claimant's identity and payout details and, outside production, a synthetic-data flag.
 * Progress lives in the URL (?claim=…&step=…) so a reload resumes the draft.
 */
export function ClaimWizard({ mode }: { mode: WizardMode }) {
  const { t, c, L, lang } = useI18n()
  const { config } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const claimId = params.get('claim') ?? undefined
  const step = Math.min(4, Math.max(1, Number(params.get('step') ?? (claimId ? 3 : 1)) || 1))
  const meta = useMeta()
  const status = useClaimStatus(claimId, { pollMs: (data) => (data?.processing ? 3000 : false) })
  const createClaim = useCreateClaim()
  const patchClaim = usePatchClaim(claimId ?? '')
  const submitClaim = useSubmitClaim(claimId ?? '')
  const [claimType, setClaimType] = useState<ClaimType | null>(null)
  const [form, setForm] = useState<DetailsForm>(EMPTY)
  const [touched, setTouched] = useState(false)
  const [locating, setLocating] = useState(false)
  const [locationError, setLocationError] = useState<string | null>(null)
  const [submitAnyway, setSubmitAnyway] = useState(false)
  const prefilled = useRef<string | null>(null)
  const assisted = mode === 'assisted'
  const nonProduction = !!config && config.environment !== 'production'

  // Resuming a draft: prefill the details once from the server.
  useEffect(() => {
    if (status.data && prefilled.current !== status.data.id) {
      prefilled.current = status.data.id
      setForm(fromStatus(status.data))
      setClaimType(status.data.claim_type)
    }
  }, [status.data])

  const goto = (next: number, id: string | undefined = claimId) => {
    const p = new URLSearchParams()
    if (id) p.set('claim', id)
    p.set('step', String(next))
    setParams(p)
    window.scrollTo({ top: 0 })
  }

  const set = <K extends keyof DetailsForm>(key: K, value: DetailsForm[K]) => setForm((f) => ({ ...f, [key]: value }))

  const errors: Partial<Record<keyof DetailsForm, string>> = {}
  if (!form.policy_number.trim()) errors.policy_number = t('common.fieldRequired')
  if (!form.incident_date) errors.incident_date = t('common.fieldRequired')
  if (!form.peril) errors.peril = t('common.fieldRequired')
  if (assisted && !claimId && !form.claimant_name.trim()) errors.claimant_name = t('common.fieldRequired')
  if (assisted && form.claimant_nik.trim() && form.claimant_nik.replace(/\D/g, '').length !== 16) errors.claimant_nik = t('register.nikInvalid')
  const err = (key: keyof DetailsForm) => (touched ? errors[key] : undefined)

  function claimant(): PartyInput | undefined {
    if (!assisted) return undefined
    const party: PartyInput = {
      name: blank(form.claimant_name)?.toUpperCase(),
      nik: blank(form.claimant_nik.replace(/\D/g, '')),
      phone: blank(form.claimant_phone),
      email: blank(form.claimant_email),
      bank_name: blank(form.bank_name),
      bank_account: blank(form.bank_account),
      bank_account_holder: blank(form.bank_account_holder)?.toUpperCase(),
    }
    const filled = Object.fromEntries(Object.entries(party).filter(([, v]) => v !== undefined)) as PartyInput
    return Object.keys(filled).length ? filled : undefined
  }

  async function saveDetails(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (Object.keys(errors).length) return
    const fields = {
      policy_number: blank(form.policy_number),
      incident_date: form.incident_date || undefined,
      incident_time: blank(form.incident_time),
      incident_location: blank(form.incident_location),
      incident_lat: form.lat ?? undefined,
      incident_lon: form.lon ?? undefined,
      peril: form.peril || undefined,
      narrative: blank(form.narrative),
      third_party_involved: form.third_party_involved,
      driver_name: blank(form.driver_name),
      workshop_name: blank(form.workshop_name),
      claimant: claimant(),
    }
    try {
      if (!claimId) {
        if (!claimType) return goto(1)
        const body: ClaimInput = { claim_type: claimType, ...fields }
        if (assisted && form.synthetic && nonProduction) body.data_class = 'SYNTHETIC'
        const created = await createClaim.mutateAsync(body)
        toast.success(t('wizard.draftCreated', { number: created.claim_number }))
        goto(3, created.id)
      } else {
        await patchClaim.mutateAsync(fields)
        toast.success(t('wizard.draftUpdated'))
        goto(3)
      }
    } catch {
      /* rendered by MutationError */
    }
  }

  function locateMe() {
    if (!('geolocation' in navigator)) {
      setLocationError(t('claim.locationUnsupported'))
      return
    }
    setLocating(true)
    setLocationError(null)
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false)
        setForm((f) => ({ ...f, lat: Number(pos.coords.latitude.toFixed(6)), lon: Number(pos.coords.longitude.toFixed(6)) }))
      },
      (e) => {
        setLocating(false)
        setLocationError(t('claim.locationError', { error: e.message || String(e.code) }))
      },
      { enableHighAccuracy: true, timeout: 15_000, maximumAge: 60_000 },
    )
  }

  async function submit() {
    if (!claimId) return
    try {
      const result = await submitClaim.mutateAsync()
      toast.success(t('wizard.submitted', { number: result.claim_number }))
      navigate(assisted ? `/work/${claimId}` : `/my/claims/${claimId}`, { replace: true })
    } catch {
      /* rendered by MutationError */
    }
  }

  const steps = [t('wizard.step.type'), t('wizard.step.details'), t('wizard.step.documents'), t('wizard.step.review')]
  const title = assisted ? t('wizard.titleAssisted') : t('wizard.title')
  const claimTypes = (meta.data?.claim_types ?? []).filter((type) => type !== 'HEALTH' || meta.data?.features.health_claims)
  const perilOptions = (meta.data?.perils ?? []).map((p) => ({ value: p, label: c('peril', p) }))

  if (claimId && status.isLoading) {
    return (
      <PageContainer width="narrow">
        <PageHeader title={title} />
        <SkeletonCard rows={6} />
      </PageContainer>
    )
  }
  if (claimId && status.error) {
    return (
      <PageContainer width="narrow">
        <PageHeader title={title} />
        <ErrorState error={status.error} onRetry={() => status.refetch()} />
      </PageContainer>
    )
  }
  const current = status.data
  if (current && current.status !== 'DRAFT') {
    return (
      <PageContainer width="narrow">
        <PageHeader title={title} />
        <Callout tone="info" title={t('wizard.notDraft')} action={<ButtonLink to={assisted ? `/work/${current.id}` : `/my/claims/${current.id}`}>{t('common.open')}</ButtonLink>}>
          {current.claim_number} · <StatusBadge kind="claim" value={current.status} label={current.status_label} />
        </Callout>
      </PageContainer>
    )
  }

  const summary = current?.checklist?.summary
  const incomplete = (current?.checklist?.items ?? []).filter((i) => i.required && (i.status === 'MISSING' || i.status === 'NEEDS_RETAKE'))
  const blocking = !!summary && (summary.missing_required > 0 || summary.needs_retake > 0)
  // Without a draft only steps 1-2 exist; once the draft exists the claim type is fixed (step 1 is skipped).
  const effectiveStep = !claimId ? (step >= 2 && claimType ? 2 : 1) : step === 1 ? 2 : step

  return (
    <PageContainer width="narrow">
      <PageHeader title={title} subtitle={current ? `${current.claim_number} · ${c('claimType', current.claim_type)}` : undefined} />
      <div className="mb-6">
        <Stepper steps={steps} current={effectiveStep - 1} label={t('wizard.stepOf', { n: effectiveStep, total: 4 })} />
        <p className="mt-2 text-xs text-slate-500">{t('wizard.stepOf', { n: effectiveStep, total: 4 })}</p>
      </div>

      {effectiveStep === 1 ? (
        <section aria-labelledby="type-heading" className="space-y-4">
          <h2 id="type-heading" className="text-lg font-semibold text-slate-900">
            {t('wizard.type.title')}
          </h2>
          {meta.isLoading ? <SkeletonCard rows={3} /> : null}
          <div role="radiogroup" aria-labelledby="type-heading" className="grid gap-3">
            {claimTypes.map((type) => {
              const selected = claimType === type
              return (
                <label
                  key={type}
                  className={`flex cursor-pointer items-start gap-3 rounded-lg border bg-white p-4 shadow-(--shadow-card) transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent-600 ${
                    selected ? 'border-accent-600 ring-1 ring-accent-600' : 'border-slate-200 hover:border-slate-400'
                  }`}
                >
                  <input type="radio" name="claim-type" value={type} checked={selected} onChange={() => setClaimType(type)} className="sr-only" />
                  <span className={`flex size-11 shrink-0 items-center justify-center rounded-lg ${selected ? 'bg-accent-700 text-white' : 'bg-slate-100 text-slate-700'}`}>{TYPE_ICON[type] ?? <Car className="size-6" aria-hidden="true" />}</span>
                  <span className="min-w-0">
                    <span className="flex items-center gap-2 font-semibold text-slate-900">
                      {c('claimType', type)}
                      {selected ? <CheckCircle2 className="size-4 text-accent-700" aria-hidden="true" /> : null}
                    </span>
                    <span className="mt-0.5 block text-sm text-slate-600">{c('claimTypeDescription', type)}</span>
                  </span>
                </label>
              )
            })}
          </div>
          <div className="flex justify-end">
            <Button variant="primary" disabled={!claimType} onClick={() => goto(2)} icon={<ArrowRight className="size-4" aria-hidden="true" />}>
              {t('common.next')}
            </Button>
          </div>
        </section>
      ) : null}

      {effectiveStep === 2 ? (
        <form onSubmit={saveDetails} noValidate className="space-y-5">
          <Card>
            <CardHeader title={t('wizard.details.title')} subtitle={claimType ? c('claimType', claimType) : undefined} />
            <CardBody className="space-y-4">
              <TextField label={t('claim.policyNumber')} value={form.policy_number} onChange={(e) => set('policy_number', e.target.value)} required hint={t('claim.policyNumberHint')} error={err('policy_number')} autoCapitalize="characters" />
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <TextField label={t('claim.incidentDate')} type="date" max={todayIso()} value={form.incident_date} onChange={(e) => set('incident_date', e.target.value)} required error={err('incident_date')} />
                <TextField label={t('claim.incidentTime')} type="time" value={form.incident_time} onChange={(e) => set('incident_time', e.target.value)} optional />
              </div>
              <SelectField label={t('claim.peril')} value={form.peril} onChange={(e) => set('peril', e.target.value)} options={perilOptions} placeholder={t('common.select')} required error={err('peril')} />
              <div>
                <TextField label={t('claim.incidentLocation')} value={form.incident_location} onChange={(e) => set('incident_location', e.target.value)} hint={t('claim.incidentLocationHint')} optional />
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <Button size="sm" onClick={locateMe} loading={locating} icon={<Crosshair className="size-4" aria-hidden="true" />}>
                    {locating ? t('claim.locating') : t('claim.useLocation')}
                  </Button>
                  {form.lat !== null && form.lon !== null ? (
                    <span className="flex items-center gap-2 text-xs text-slate-600">
                      {t('claim.locationSet', { lat: form.lat, lon: form.lon })}
                      <button type="button" className="link" onClick={() => setForm((f) => ({ ...f, lat: null, lon: null }))}>
                        {t('claim.clearLocation')}
                      </button>
                    </span>
                  ) : null}
                </div>
                {locationError ? <p className="mt-1 text-xs text-fail-700">{locationError}</p> : null}
              </div>
              <CheckboxField label={t('claim.thirdParty')} hint={t('claim.thirdPartyHint')} checked={form.third_party_involved} onChange={(e) => set('third_party_involved', e.target.checked)} />
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <TextField label={t('claim.driverName')} value={form.driver_name} onChange={(e) => set('driver_name', e.target.value)} optional autoComplete="name" />
                <TextField label={t('claim.workshop')} value={form.workshop_name} onChange={(e) => set('workshop_name', e.target.value)} optional />
              </div>
              <TextareaField label={t('claim.narrative')} value={form.narrative} onChange={(e) => set('narrative', e.target.value)} hint={t('claim.narrativeHint')} rows={5} maxLength={5000} optional />
            </CardBody>
          </Card>

          {assisted ? (
            <Card>
              <CardHeader title={t('wizard.claimant.title')} subtitle={claimId ? t('wizard.claimant.keepHint') : undefined} />
              <CardBody className="space-y-4">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <TextField label={t('claim.claimantName')} value={form.claimant_name} onChange={(e) => set('claimant_name', e.target.value)} required={!claimId} error={err('claimant_name')} />
                  <TextField label={t('claim.claimantNik')} inputMode="numeric" value={form.claimant_nik} onChange={(e) => set('claimant_nik', e.target.value)} optional error={err('claimant_nik')} maxLength={20} />
                  <TextField label={t('claim.claimantPhone')} type="tel" value={form.claimant_phone} onChange={(e) => set('claimant_phone', e.target.value)} optional />
                  <TextField label={t('claim.claimantEmail')} type="email" value={form.claimant_email} onChange={(e) => set('claimant_email', e.target.value)} optional />
                  <TextField label={t('claim.bankName')} value={form.bank_name} onChange={(e) => set('bank_name', e.target.value)} optional />
                  <TextField label={t('claim.bankAccount')} inputMode="numeric" value={form.bank_account} onChange={(e) => set('bank_account', e.target.value)} optional />
                  <TextField label={t('claim.accountHolder')} value={form.bank_account_holder} onChange={(e) => set('bank_account_holder', e.target.value)} optional containerClassName="sm:col-span-2" />
                </div>
                {nonProduction && !claimId ? <CheckboxField label={t('wizard.synthetic')} hint={t('wizard.syntheticHint')} checked={form.synthetic} onChange={(e) => set('synthetic', e.target.checked)} /> : null}
              </CardBody>
            </Card>
          ) : null}

          <MutationError error={createClaim.error ?? patchClaim.error} />
          <div className="flex flex-wrap justify-between gap-2">
            <Button onClick={() => (claimId ? goto(3) : goto(1))} icon={<ArrowLeft className="size-4" aria-hidden="true" />}>
              {claimId ? t('common.cancel') : t('common.back')}
            </Button>
            <Button type="submit" variant="primary" loading={createClaim.isPending || patchClaim.isPending} icon={<ArrowRight className="size-4" aria-hidden="true" />}>
              {t('wizard.saveAndContinue')}
            </Button>
          </div>
        </form>
      ) : null}

      {effectiveStep === 3 && current ? (
        <section aria-labelledby="docs-heading" className="space-y-4">
          <div>
            <h2 id="docs-heading" className="text-lg font-semibold text-slate-900">
              {t('wizard.documents.title')}
            </h2>
            <p className="text-sm text-slate-600">{t('wizard.documents.subtitle')}</p>
          </div>
          {current.processing ? (
            <p className="flex items-center gap-2 text-sm text-info-700" role="status">
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              {t('checklist.processing')}
            </p>
          ) : null}
          <ChecklistView claimId={current.id} checklist={current.checklist} files={current.files} canUpload={current.can_upload} canDelete maxFileMb={meta.data?.limits.max_file_mb} showOtherUpload />
          <div className="flex flex-wrap justify-between gap-2">
            <Button onClick={() => goto(2)} icon={<ArrowLeft className="size-4" aria-hidden="true" />}>
              {t('common.back')}
            </Button>
            <Button variant="primary" onClick={() => goto(4)} icon={<ArrowRight className="size-4" aria-hidden="true" />}>
              {t('wizard.toReview')}
            </Button>
          </div>
        </section>
      ) : null}

      {effectiveStep === 4 && current ? (
        <section aria-labelledby="review-heading" className="space-y-4">
          <h2 id="review-heading" className="text-lg font-semibold text-slate-900">
            {t('wizard.review.title')}
          </h2>
          <Card>
            <CardHeader title={t('wizard.review.details')} actions={<Button size="sm" onClick={() => goto(2)}>{t('common.edit')}</Button>} />
            <CardBody>
              <KeyValue
                items={[
                  { label: t('claim.type'), value: c('claimType', current.claim_type) },
                  { label: t('claim.policyNumber'), value: current.policy_number ?? '—' },
                  { label: t('claim.incidentDate'), value: `${formatDate(current.incident_date, lang)}${current.incident_time ? `, ${current.incident_time}` : ''}` },
                  { label: t('claim.peril'), value: c('peril', current.peril) },
                  { label: t('claim.incidentLocation'), value: current.incident_location ?? '—' },
                  { label: t('claim.thirdParty'), value: current.third_party_involved ? t('common.yes') : t('common.no') },
                  { label: t('claim.driverName'), value: current.driver_name ?? '—' },
                  { label: t('claim.workshop'), value: current.workshop_name ?? '—' },
                ]}
              />
              {current.narrative ? <p className="mt-4 rounded-md bg-slate-50 p-3 text-sm whitespace-pre-line text-slate-700">{current.narrative}</p> : null}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={t('wizard.review.documents')} actions={<Button size="sm" onClick={() => goto(3)}>{t('common.edit')}</Button>} />
            <CardBody className="space-y-3">
              {current.processing || (summary?.pending ?? 0) > 0 ? (
                <p className="flex items-center gap-2 text-sm text-info-700" role="status">
                  <Spinner className="text-info-700" />
                  {t('wizard.review.pending')}
                </p>
              ) : null}
              {incomplete.length === 0 ? (
                <Callout tone="pass">{t('wizard.review.complete')}</Callout>
              ) : (
                <>
                  <p className="text-sm font-medium text-slate-800">{t('wizard.review.incomplete')}</p>
                  <ul className="space-y-1.5">
                    {incomplete.map((item) => (
                      <li key={item.key} className="flex flex-wrap items-center gap-2 text-sm">
                        <StatusBadge kind="checklist" value={item.status} />
                        <span>{L(item.label)}</span>
                        {item.blocking ? <Badge tone="accent">{t('checklist.blocking')}</Badge> : null}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {blocking ? (
                <CheckboxField label={t('wizard.review.submitAnyway')} checked={submitAnyway} onChange={(e) => setSubmitAnyway(e.target.checked)} containerClassName="rounded-md border border-warn-200 bg-warn-50 p-3" />
              ) : null}
            </CardBody>
          </Card>
          {submitClaim.error ? (
            <MutationError error={submitClaim.error} />
          ) : blocking && !submitAnyway ? (
            <p className="text-xs text-slate-500">{t('wizard.review.needsConfirm')}</p>
          ) : null}
          <div className="flex flex-wrap justify-between gap-2">
            <Button onClick={() => goto(3)} icon={<ArrowLeft className="size-4" aria-hidden="true" />}>
              {t('common.back')}
            </Button>
            <Button variant="primary" onClick={submit} loading={submitClaim.isPending} disabled={blocking && !submitAnyway} icon={<Send className="size-4" aria-hidden="true" />}>
              {t('wizard.submit')}
            </Button>
          </div>
        </section>
      ) : null}
    </PageContainer>
  )
}

export function NewClaimPage() {
  return <ClaimWizard mode="portal" />
}
