import { Download, FileUp } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useBulkImport, useExportCorrections } from '../../api/hooks'
import { Button } from '../../components/Button'
import { Card, CardBody, CardHeader, KeyValue } from '../../components/Card'
import { Callout, MutationError } from '../../components/Feedback'
import { CheckboxField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { Table, Td, Th, THead } from '../../components/Table'
import { FilePicker } from '../../components/FileUpload'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { downloadBlob } from '../../lib/download'
import { formatNumber } from '../../lib/format'

/** Historical bulk import (CL-FR-91) and the training-data export of officer corrections (CL-FR-23). */
export function DataPage() {
  const { t } = useI18n()
  return (
    <div className="space-y-6">
      <PageHeader title={t('data.title')} />
      <BulkImport />
      <ExportCorrections />
    </div>
  )
}

function BulkImport() {
  const { t, lang } = useI18n()
  const bulk = useBulkImport()
  const [claims, setClaims] = useState<File | null>(null)
  const [photos, setPhotos] = useState<File | null>(null)
  const [touched, setTouched] = useState(false)
  const result = bulk.data

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (!claims) return
    try {
      await bulk.mutateAsync({ claims, photos })
    } catch {
      /* MutationError */
    }
  }

  return (
    <Card labelledBy="bulk-heading">
      <CardHeader id="bulk-heading" title={t('data.bulk')} subtitle={t('data.bulkHint')} />
      <CardBody className="space-y-4">
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FilePicker label={t('data.jsonl')} accept=".jsonl,.ndjson,application/x-ndjson,application/json,text/plain" file={claims} onChange={setClaims} required error={touched && !claims ? t('data.chooseFile') : null} />
            <FilePicker label={t('data.zip')} accept=".zip,application/zip" file={photos} onChange={setPhotos} />
          </div>
          <Button type="submit" variant="primary" icon={<FileUp className="size-4" aria-hidden="true" />} loading={bulk.isPending}>
            {t('data.import')}
          </Button>
          <MutationError error={bulk.error} />
        </form>
        {result ? (
          <section aria-labelledby="bulk-result" className="space-y-3">
            <h3 id="bulk-result" className="text-sm font-semibold text-slate-900">
              {t('data.result')}
            </h3>
            <Callout tone={result.error_count ? 'warn' : 'pass'}>
              <KeyValue
                columns={3}
                items={[
                  { label: t('data.imported'), value: formatNumber(result.imported, lang) },
                  { label: t('data.skipped'), value: formatNumber(result.skipped_existing, lang) },
                  { label: t('data.photos'), value: formatNumber(result.photos_indexed, lang) },
                  { label: t('data.errors'), value: formatNumber(result.error_count, lang) },
                ]}
              />
            </Callout>
            {result.errors.length ? (
              <div className="relative max-h-72 overflow-y-auto">
                <Table caption={t('data.errors')}>
                  <THead>
                    <tr>
                      <Th>{t('data.col.line')}</Th>
                      <Th>{t('data.col.error')}</Th>
                    </tr>
                  </THead>
                  <tbody>
                    {result.errors.map((e, i) => (
                      <tr key={`${e.line}-${i}`}>
                        <Td className="tabular">{e.line}</Td>
                        <Td className="font-mono text-xs">{e.error}</Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            ) : null}
          </section>
        ) : null}
      </CardBody>
    </Card>
  )
}

function ExportCorrections() {
  const { t } = useI18n()
  const toast = useToast()
  const exporter = useExportCorrections()
  const [onlyNew, setOnlyNew] = useState(true)
  return (
    <Card labelledBy="export-heading">
      <CardHeader id="export-heading" title={t('data.export')} subtitle={t('data.exportHint')} />
      <CardBody className="space-y-3">
        <CheckboxField label={t('data.onlyNew')} checked={onlyNew} onChange={(e) => setOnlyNew(e.target.checked)} />
        <Button
          icon={<Download className="size-4" aria-hidden="true" />}
          loading={exporter.isPending}
          onClick={async () => {
            try {
              const { blob, filename } = await exporter.mutateAsync(onlyNew)
              const name = filename ?? 'corrections.jsonl'
              downloadBlob(blob, name)
              toast.success(t('data.downloaded', { name }))
            } catch {
              /* MutationError */
            }
          }}
        >
          {t('data.downloadJsonl')}
        </Button>
        <MutationError error={exporter.error} />
      </CardBody>
    </Card>
  )
}
