import { FileUp, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { useAddPrice, useDeletePrice, useImportPrices, useLaborRates, useMeta, usePriceGaps, usePriceList, useUpsertLaborRate } from '../../api/hooks'
import type { LaborRate, PriceItem } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button, IconButton } from '../../components/Button'
import { Card, CardBody, CardHeader } from '../../components/Card'
import { ConfirmDialog } from '../../components/Dialog'
import { Callout, EmptyState, ErrorState, MutationError } from '../../components/Feedback'
import { AmountField, CheckboxField, SelectField, TextField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { Money } from '../../components/MoneyRange'
import { DataTable } from '../../components/Table'
import { FilePicker } from '../../components/FileUpload'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { formatDateTime } from '../../lib/format'
import { useDebouncedValue } from '../../lib/hooks'

/** Parts price list (filter, add, delete, CSV import), regional labour rates and the price-list gap report. */
export function PricingPage() {
  const { t } = useI18n()
  return (
    <div className="space-y-6">
      <PageHeader title={t('price.title')} subtitle={t('price.subtitle')} />
      <PriceListSection />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <LaborRatesSection />
        <GapsSection />
      </div>
    </div>
  )
}

function usePartOptions() {
  const meta = useMeta()
  const { L } = useI18n()
  return Object.entries(meta.data?.parts ?? {})
    .map(([code, info]) => ({ value: code, label: L(info.label) }))
    .sort((a, b) => a.label.localeCompare(b.label))
}

function PriceListSection() {
  const { t, L, lang } = useI18n()
  const toast = useToast()
  const meta = useMeta()
  const partOptions = usePartOptions()
  const [make, setMake] = useState('')
  const [part, setPart] = useState('')
  const debouncedMake = useDebouncedValue(make.trim(), 300)
  const prices = usePriceList({ make: debouncedMake || undefined, part: part || undefined })
  const remove = useDeletePrice()
  const [deleting, setDeleting] = useState<PriceItem | null>(null)
  const partLabel = (code: string) => L(meta.data?.parts[code]?.label, code)

  return (
    <Card labelledBy="prices-heading">
      <CardHeader id="prices-heading" title={t('price.title')} />
      <CardBody className="space-y-4">
        <div className="flex flex-wrap items-end gap-3">
          <TextField label={t('price.filterMake')} value={make} onChange={(e) => setMake(e.target.value)} placeholder="TOYOTA" containerClassName="w-48" />
          <SelectField label={t('price.filterPart')} value={part} onChange={(e) => setPart(e.target.value)} options={partOptions} placeholder={t('price.allParts')} containerClassName="w-60" />
        </div>
        {prices.error ? (
          <ErrorState error={prices.error} onRetry={() => prices.refetch()} />
        ) : (
          <div className="relative max-h-[28rem] overflow-y-auto">
            <DataTable
              caption={t('price.title')}
              rows={prices.data?.items}
              loading={prices.isLoading}
              rowKey={(p) => p.id}
              empty={<EmptyState title={t('price.noItems')} />}
              columns={[
                { key: 'make', header: t('price.col.make'), cell: (p) => <span className="font-medium">{p.make}</span> },
                { key: 'model', header: t('price.col.model'), cell: (p) => p.model },
                { key: 'years', header: t('price.col.years'), cell: (p) => <span className="tabular">{`${p.year_from}–${p.year_to}`}</span> },
                { key: 'part', header: t('price.col.part'), cell: (p) => partLabel(p.part) },
                { key: 'low', header: t('price.col.low'), align: 'right', cell: (p) => <Money value={p.price_low} /> },
                { key: 'high', header: t('price.col.high'), align: 'right', cell: (p) => <Money value={p.price_high} /> },
                { key: 'source', header: t('common.source'), cell: (p) => <span className="text-xs text-slate-500">{p.source ?? '—'} · {formatDateTime(p.updated_at, lang)}</span> },
                {
                  key: 'delete',
                  header: <span className="sr-only">{t('common.actions')}</span>,
                  align: 'right',
                  cell: (p) => <IconButton label={`${t('common.delete')} ${p.make} ${p.model} ${partLabel(p.part)}`} icon={<Trash2 className="size-4 text-fail-700" aria-hidden="true" />} onClick={() => setDeleting(p)} />,
                },
              ]}
            />
          </div>
        )}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <AddPriceForm partOptions={partOptions} />
          <ImportCsvForm />
        </div>
      </CardBody>
      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title={t('price.deleteTitle')}
        confirmLabel={t('common.delete')}
        confirmVariant="danger"
        onConfirm={async () => {
          if (!deleting) return
          await remove.mutateAsync(deleting.id)
          toast.success(t('price.deleted'))
        }}
      >
        {deleting ? <p>{t('price.deleteBody', { part: partLabel(deleting.part), make: deleting.make, model: deleting.model })}</p> : null}
      </ConfirmDialog>
    </Card>
  )
}

function AddPriceForm({ partOptions }: { partOptions: { value: string; label: string }[] }) {
  const { t } = useI18n()
  const toast = useToast()
  const add = useAddPrice()
  const [make, setMake] = useState('')
  const [model, setModel] = useState('*')
  const [yearFrom, setYearFrom] = useState('1990')
  const [yearTo, setYearTo] = useState('2100')
  const [part, setPart] = useState('')
  const [low, setLow] = useState<number | null>(null)
  const [high, setHigh] = useState<number | null>(null)
  const [touched, setTouched] = useState(false)
  const rangeInvalid = low !== null && high !== null && low > high
  const valid = make.trim() && model.trim() && part && low && high && !rangeInvalid && Number(yearFrom) <= Number(yearTo)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (!valid || low === null || high === null) return
    try {
      await add.mutateAsync({ make: make.trim(), model: model.trim(), year_from: Number(yearFrom), year_to: Number(yearTo), part, price_low: low, price_high: high })
      toast.success(t('price.added'))
      setPart('')
      setLow(null)
      setHigh(null)
      setTouched(false)
    } catch {
      /* MutationError */
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3 rounded-lg border border-slate-200 p-4" noValidate>
      <h3 className="text-sm font-semibold text-slate-900">{t('price.add')}</h3>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <TextField label={t('price.col.make')} value={make} onChange={(e) => setMake(e.target.value)} required error={touched && !make.trim() ? t('common.fieldRequired') : null} />
        <TextField label={t('price.col.model')} value={model} onChange={(e) => setModel(e.target.value)} required hint={t('price.modelHint')} />
        <TextField label={t('price.yearFrom')} type="number" min={1950} max={2100} value={yearFrom} onChange={(e) => setYearFrom(e.target.value)} />
        <TextField label={t('price.yearTo')} type="number" min={1950} max={2100} value={yearTo} onChange={(e) => setYearTo(e.target.value)} />
        <SelectField label={t('price.col.part')} value={part} onChange={(e) => setPart(e.target.value)} options={partOptions} placeholder={t('common.select')} required error={touched && !part ? t('common.fieldRequired') : null} containerClassName="sm:col-span-2" />
        <AmountField label={t('price.col.low')} value={low} onValueChange={setLow} required error={touched && !low ? t('common.fieldRequired') : null} />
        <AmountField label={t('price.col.high')} value={high} onValueChange={setHigh} required error={rangeInvalid ? t('price.rangeInvalid') : touched && !high ? t('common.fieldRequired') : null} />
      </div>
      <MutationError error={add.error} />
      <Button type="submit" variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} loading={add.isPending}>
        {t('price.add')}
      </Button>
    </form>
  )
}

function ImportCsvForm() {
  const { t } = useI18n()
  const importPrices = useImportPrices()
  const [file, setFile] = useState<File | null>(null)
  const result = importPrices.data
  return (
    <form
      className="space-y-3 rounded-lg border border-slate-200 p-4"
      onSubmit={async (e) => {
        e.preventDefault()
        if (!file) return
        try {
          await importPrices.mutateAsync(file)
        } catch {
          /* MutationError */
        }
      }}
    >
      <h3 className="text-sm font-semibold text-slate-900">{t('price.import')}</h3>
      <p className="text-xs text-slate-600">{t('price.importHint')}</p>
      <FilePicker label={t('price.importFile')} accept=".csv,text/csv" file={file} onChange={setFile} required />
      <Button type="submit" icon={<FileUp className="size-4" aria-hidden="true" />} loading={importPrices.isPending} disabled={!file}>
        {t('price.import')}
      </Button>
      <MutationError error={importPrices.error} />
      {result ? (
        <Callout tone={result.errors.length ? 'warn' : 'pass'} title={t('price.importResult', { added: result.added, errors: result.errors.length })}>
          {result.errors.length ? (
            <ul className="mt-1 max-h-40 list-disc overflow-y-auto pl-5 text-xs">
              {result.errors.map((e) => (
                <li key={`${e.line}-${e.error}`}>
                  {t('data.col.line')} {e.line}: {e.error}
                </li>
              ))}
            </ul>
          ) : null}
        </Callout>
      ) : null}
    </form>
  )
}

function LaborRatesSection() {
  const { t } = useI18n()
  const rates = useLaborRates()
  return (
    <Card labelledBy="labour-heading">
      <CardHeader id="labour-heading" title={t('price.labour')} />
      <CardBody className="space-y-4">
        {rates.error ? <ErrorState error={rates.error} onRetry={() => rates.refetch()} /> : null}
        <div className="relative overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">{t('price.labour')}</caption>
            <thead className="bg-slate-50 text-xs text-slate-600 uppercase">
              <tr>
                <th scope="col" className="px-3 py-2">{t('price.col.region')}</th>
                <th scope="col" className="px-3 py-2">{t('price.col.rate')}</th>
                <th scope="col" className="px-3 py-2">{t('price.col.paint')}</th>
                <th scope="col" className="px-3 py-2">
                  <span className="sr-only">{t('common.actions')}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {(rates.data?.items ?? []).map((rate) => (
                <LaborRateRow key={rate.id} rate={rate} />
              ))}
            </tbody>
          </table>
        </div>
        <NewLaborRate />
      </CardBody>
    </Card>
  )
}

function LaborRateRow({ rate }: { rate: LaborRate }) {
  const { t, lang } = useI18n()
  const toast = useToast()
  const upsert = useUpsertLaborRate()
  const [hour, setHour] = useState(String(rate.rate_per_hour))
  const [paint, setPaint] = useState(String(rate.paint_per_panel))
  useEffect(() => {
    setHour(String(rate.rate_per_hour))
    setPaint(String(rate.paint_per_panel))
  }, [rate.rate_per_hour, rate.paint_per_panel])
  const changed = Number(hour) !== rate.rate_per_hour || Number(paint) !== rate.paint_per_panel
  const valid = Number(hour) > 0 && Number(paint) > 0
  const input = 'w-32 rounded border border-slate-300 px-2 py-1 text-sm tabular'
  return (
    <tr className="border-t border-slate-100">
      <th scope="row" className="px-3 py-1.5 font-medium">
        {rate.region}
      </th>
      <td className="px-3 py-1.5">
        <input className={input} inputMode="numeric" value={hour} onChange={(e) => setHour(e.target.value.replace(/\D/g, ''))} aria-label={`${t('price.col.rate')} — ${rate.region}`} />
        <span className="ml-2 text-xs text-slate-500">{new Intl.NumberFormat(lang === 'id' ? 'id-ID' : 'en-US').format(Number(hour) || 0)}</span>
      </td>
      <td className="px-3 py-1.5">
        <input className={input} inputMode="numeric" value={paint} onChange={(e) => setPaint(e.target.value.replace(/\D/g, ''))} aria-label={`${t('price.col.paint')} — ${rate.region}`} />
      </td>
      <td className="px-3 py-1.5 text-right">
        <IconButton
          label={`${t('common.save')} ${rate.region}`}
          icon={<Save className="size-4" aria-hidden="true" />}
          disabled={!changed || !valid}
          loading={upsert.isPending}
          onClick={async () => {
            try {
              await upsert.mutateAsync({ region: rate.region, rate_per_hour: Number(hour), paint_per_panel: Number(paint) })
              toast.success(t('price.rateSaved', { region: rate.region }))
            } catch (error) {
              toast.error(error)
            }
          }}
        />
      </td>
    </tr>
  )
}

function NewLaborRate() {
  const { t } = useI18n()
  const toast = useToast()
  const upsert = useUpsertLaborRate()
  const [region, setRegion] = useState('')
  const [hour, setHour] = useState<number | null>(null)
  const [paint, setPaint] = useState<number | null>(null)
  return (
    <form
      className="grid grid-cols-1 items-end gap-3 sm:grid-cols-[1fr_1fr_1fr_auto]"
      onSubmit={async (e) => {
        e.preventDefault()
        if (region.trim().length < 2 || !hour || !paint) return
        try {
          await upsert.mutateAsync({ region: region.trim(), rate_per_hour: hour, paint_per_panel: paint })
          toast.success(t('price.rateSaved', { region: region.trim().toUpperCase() }))
          setRegion('')
          setHour(null)
          setPaint(null)
        } catch (error) {
          toast.error(error)
        }
      }}
    >
      <TextField label={t('price.col.region')} value={region} onChange={(e) => setRegion(e.target.value)} placeholder="DKI JAKARTA" />
      <AmountField label={t('price.col.rate')} value={hour} onValueChange={setHour} />
      <AmountField label={t('price.col.paint')} value={paint} onValueChange={setPaint} />
      <Button type="submit" icon={<Plus className="size-4" aria-hidden="true" />} loading={upsert.isPending} disabled={region.trim().length < 2 || !hour || !paint}>
        {t('price.addRegion')}
      </Button>
    </form>
  )
}

function GapsSection() {
  const { t, L, lang } = useI18n()
  const meta = useMeta()
  const [includeResolved, setIncludeResolved] = useState(false)
  const gaps = usePriceGaps(includeResolved)
  return (
    <Card labelledBy="gaps-heading">
      <CardHeader id="gaps-heading" title={t('price.gaps')} subtitle={t('price.gapsHint')} actions={<CheckboxField label={t('price.includeResolved')} checked={includeResolved} onChange={(e) => setIncludeResolved(e.target.checked)} />} />
      <CardBody>
        {gaps.error ? (
          <ErrorState error={gaps.error} onRetry={() => gaps.refetch()} />
        ) : (
          <DataTable
            caption={t('price.gaps')}
            rows={gaps.data?.items}
            loading={gaps.isLoading}
            rowKey={(g) => g.id}
            empty={<EmptyState title={t('price.noGaps')} />}
            columns={[
              { key: 'vehicle', header: t('pol.col.vehicle'), cell: (g) => `${g.make} ${g.model}${g.year ? ` (${g.year})` : ''}` },
              { key: 'part', header: t('price.col.part'), cell: (g) => L(meta.data?.parts[g.part]?.label, g.part) },
              { key: 'occ', header: t('price.col.occurrences'), align: 'right', cell: (g) => g.occurrences },
              { key: 'last', header: t('price.col.lastSeen'), cell: (g) => <span className="text-xs">{formatDateTime(g.last_seen_at, lang)}</span> },
              { key: 'status', header: t('common.status'), cell: (g) => (g.resolved ? <Badge tone="pass">{t('price.resolved')}</Badge> : <Badge tone="warn">{t('price.openGap')}</Badge>) },
            ]}
          />
        )}
      </CardBody>
    </Card>
  )
}
