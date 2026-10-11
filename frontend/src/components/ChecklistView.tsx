import { Camera, FileText, Lightbulb, Paperclip, RotateCcw, Trash2, Upload } from 'lucide-react'
import { useState } from 'react'
import { useDeleteFile, useUploadFiles } from '../api/hooks'
import type { Checklist, ChecklistItem, FileView, QualityIssue, UploadResult } from '../api/types'
import { useI18n } from '../i18n'
import { Badge } from './Badge'
import { IconButton } from './Button'
import { Callout } from './Feedback'
import { DOCUMENT_ACCEPT, FileUpload, PHOTO_ACCEPT } from './FileUpload'
import { StatusBadge } from './StatusBadge'
import { useToast } from './Toast'

const OTHER_KEY = '__other__'

export interface ChecklistViewProps {
  claimId: string
  checklist: Checklist | null
  files: FileView[]
  canUpload: boolean
  /** Remove own files (draft / waiting for documents). */
  canDelete?: boolean
  maxFileMb?: number
  /** "missing": only required items still missing (status page). */
  filter?: 'all' | 'missing'
  showOtherUpload?: boolean
}

/**
 * One row per checklist item: status, required marker, capture guidance for photo slots, upload / camera button,
 * the instant quality verdict after each upload and a Retake button that replaces the file (CL-FR-02/03/04).
 */
export function ChecklistView({ claimId, checklist, files, canUpload, canDelete = false, maxFileMb, filter = 'all', showOtherUpload = false }: ChecklistViewProps) {
  const { t } = useI18n()
  const toast = useToast()
  const upload = useUploadFiles(claimId)
  const remove = useDeleteFile(claimId)
  const [busy, setBusy] = useState<Record<string, boolean>>({})
  const [results, setResults] = useState<Record<string, UploadResult[]>>({})

  const filesById = new Map(files.map((f) => [f.id, f]))
  const items = (checklist?.items ?? []).filter((item) => filter === 'all' || (item.status === 'MISSING' && item.required))

  async function send(key: string, picked: File[], declaredType: string | null, declaredSlot: string | null, replacesFileId: string | null = null) {
    setBusy((b) => ({ ...b, [key]: true }))
    try {
      const response = await upload.mutateAsync({ files: picked, declaredType, declaredSlot, replacesFileId })
      setResults((r) => ({ ...r, [key]: response.results }))
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy((b) => ({ ...b, [key]: false }))
    }
  }

  async function deleteFile(file: FileView) {
    try {
      await remove.mutateAsync(file.id)
      setResults((r) => Object.fromEntries(Object.entries(r).map(([k, list]) => [k, list.filter((res) => !(res.ok && res.file.id === file.id))])))
    } catch (error) {
      toast.error(error)
    }
  }

  const required = (checklist?.items ?? []).filter((i) => i.required)
  const done = required.filter((i) => i.status === 'SATISFIED' || i.status === 'SATISFIED_BY_SYSTEM').length

  return (
    <div className="space-y-3">
      {filter === 'all' && checklist ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <p className="font-medium text-slate-800">{t('checklist.progress', { done, total: required.length })}</p>
          {maxFileMb ? <p className="text-xs text-slate-500">{t('checklist.accepts', { mb: maxFileMb })}</p> : null}
        </div>
      ) : null}
      {!canUpload ? <Callout tone="info">{t('checklist.locked')}</Callout> : null}
      <ul className="space-y-3">
        {items.map((item) => (
          <ChecklistRow
            key={item.key}
            item={item}
            files={item.file_ids.map((id) => filesById.get(id)).filter((f): f is FileView => !!f)}
            canUpload={canUpload}
            canDelete={canDelete}
            busy={!!busy[item.key]}
            results={results[item.key]}
            onUpload={(picked, replaces) => send(item.key, picked, item.slot ? null : item.doc_type, item.slot, replaces)}
            onDelete={deleteFile}
          />
        ))}
      </ul>
      {showOtherUpload && canUpload ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white p-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="flex items-center gap-1.5 text-sm font-medium text-slate-900">
                <Paperclip className="size-4 text-slate-500" aria-hidden="true" />
                {t('checklist.otherDocs')}
              </p>
              <p className="text-xs text-slate-500">{t('checklist.otherDocsHint')}</p>
            </div>
            <FileUpload
              label={t('checklist.upload')}
              icon={<Upload className="size-4" aria-hidden="true" />}
              multiple
              loading={!!busy[OTHER_KEY]}
              onFiles={(picked) => send(OTHER_KEY, picked, null, null)}
            />
          </div>
          <UploadResults results={results[OTHER_KEY]} onRetake={(fileId, picked) => send(OTHER_KEY, picked, null, null, fileId)} busy={!!busy[OTHER_KEY]} photo={false} />
        </div>
      ) : null}
    </div>
  )
}

interface ChecklistRowProps {
  item: ChecklistItem
  files: FileView[]
  canUpload: boolean
  canDelete: boolean
  busy: boolean
  results?: UploadResult[]
  onUpload: (files: File[], replacesFileId: string | null) => void
  onDelete: (file: FileView) => void
}

function ChecklistRow({ item, files, canUpload, canDelete, busy, results, onUpload, onDelete }: ChecklistRowProps) {
  const { t, L } = useI18n()
  const photo = !!item.slot
  const hintId = `hint-${item.key}`
  const label = L(item.label)
  const shownInResults = new Set((results ?? []).filter((r) => r.ok).map((r) => (r.ok ? r.file.id : '')))
  const retakeFiles = files.filter((f) => f.needs_retake && !shownInResults.has(f.id))

  return (
    <li className="rounded-lg border border-slate-200 bg-white p-3 shadow-(--shadow-card)">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2.5">
          <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md bg-slate-100 text-slate-600" aria-hidden="true">
            {photo ? <Camera className="size-4" /> : <FileText className="size-4" />}
          </span>
          <div className="min-w-0">
            <p className="font-medium text-slate-900">{label}</p>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <StatusBadge kind="checklist" value={item.status} />
              {item.required ? <Badge tone={item.blocking ? 'accent' : 'neutral'}>{item.blocking ? t('checklist.blocking') : t('checklist.required')}</Badge> : <Badge tone="muted">{t('checklist.optional')}</Badge>}
            </div>
          </div>
        </div>
        {canUpload ? (
          <FileUpload
            label={photo ? (files.length ? t('checklist.addMore') : t('checklist.takePhoto')) : files.length ? t('checklist.addMore') : t('checklist.upload')}
            icon={photo ? <Camera className="size-4" aria-hidden="true" /> : <Upload className="size-4" aria-hidden="true" />}
            accept={photo ? PHOTO_ACCEPT : DOCUMENT_ACCEPT}
            capture={photo ? 'environment' : undefined}
            multiple={!photo || item.slot === 'DAMAGE_CLOSEUP'}
            loading={busy}
            variant={item.status === 'MISSING' && item.required ? 'primary' : 'secondary'}
            describedBy={item.hint ? hintId : undefined}
            onFiles={(picked) => onUpload(picked, null)}
          />
        ) : null}
      </div>
      {item.hint ? (
        <p id={hintId} className="mt-2 flex items-start gap-1.5 rounded-md bg-slate-50 px-2.5 py-2 text-xs text-slate-700">
          <Lightbulb className="mt-0.5 size-3.5 shrink-0 text-warn-600" aria-hidden="true" />
          <span>
            <span className="font-medium">{t('checklist.guidance')}: </span>
            {L(item.hint)}
          </span>
        </p>
      ) : null}
      {files.length ? (
        <ul className="mt-2 space-y-1" aria-label={t('checklist.files')}>
          {files.map((file) => (
            <li key={file.id} className="flex items-center justify-between gap-2 text-xs text-slate-600">
              <span className="flex min-w-0 items-center gap-1.5">
                <Paperclip className="size-3.5 shrink-0" aria-hidden="true" />
                <a href={file.download_url} target="_blank" rel="noreferrer" className="link truncate">
                  {file.filename}
                </a>
                {file.needs_retake ? <Badge tone="warn" icon={<RotateCcw />}>{t('ev.needsRetake')}</Badge> : null}
              </span>
              {canDelete ? <IconButton label={`${t('common.delete')} ${file.filename}`} icon={<Trash2 className="size-3.5" aria-hidden="true" />} onClick={() => onDelete(file)} /> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {retakeFiles.map((file) => (
        <RetakeNotice key={file.id} fileName={file.filename} issues={file.quality_issues.filter((i) => i.severity === 'fail')} photo={photo} busy={busy} canUpload={canUpload} onRetake={(picked) => onUpload(picked, file.id)} />
      ))}
      <UploadResults results={results} busy={busy} photo={photo} onRetake={(fileId, picked) => onUpload(picked, fileId)} />
    </li>
  )
}

function IssueList({ issues }: { issues: QualityIssue[] }) {
  const { L } = useI18n()
  return (
    <ul className="mt-1 list-disc space-y-0.5 pl-5">
      {issues.map((issue) => (
        <li key={issue.code}>
          <span className="font-medium">{L(issue.title)}:</span> {L(issue.message)}
        </li>
      ))}
    </ul>
  )
}

function RetakeNotice({ fileName, issues, photo, busy, canUpload, onRetake }: { fileName: string; issues: QualityIssue[]; photo: boolean; busy: boolean; canUpload: boolean; onRetake: (files: File[]) => void }) {
  const { t } = useI18n()
  return (
    <Callout
      tone="warn"
      className="mt-2"
      title={`${fileName} — ${t('checklist.qualityRetake')}`}
      action={
        canUpload ? (
          <FileUpload
            label={photo ? t('checklist.retake') : t('checklist.reupload')}
            icon={<RotateCcw className="size-4" aria-hidden="true" />}
            accept={photo ? PHOTO_ACCEPT : DOCUMENT_ACCEPT}
            capture={photo ? 'environment' : undefined}
            loading={busy}
            onFiles={(picked) => onRetake(picked.slice(0, 1))}
          />
        ) : null
      }
    >
      {issues.length ? <IssueList issues={issues} /> : null}
    </Callout>
  )
}

/** Instant verdict for the last upload: errors, duplicates, quality issues and a Retake button. */
function UploadResults({ results, busy, photo, onRetake }: { results?: UploadResult[]; busy: boolean; photo: boolean; onRetake: (fileId: string, files: File[]) => void }) {
  const { t, L } = useI18n()
  if (!results?.length) return null
  return (
    <div className="mt-2 space-y-2" aria-live="polite">
      {results.map((result, index) => {
        if (!result.ok) {
          return (
            <Callout key={`err-${index}`} tone="fail">
              {t('checklist.uploadFailed', { name: result.filename, error: L(result.error.message) })}
            </Callout>
          )
        }
        if (result.duplicate) {
          return (
            <Callout key={result.file.id} tone="info">
              {result.message ? L(result.message.message) : t('checklist.duplicate')}
            </Callout>
          )
        }
        const fails = result.quality_issues.filter((i) => i.severity === 'fail')
        const warns = result.quality_issues.filter((i) => i.severity !== 'fail')
        if (fails.length) {
          return (
            <Callout
              key={result.file.id}
              tone="warn"
              title={`${result.file.filename} — ${t('checklist.qualityRetake')}`}
              action={
                <FileUpload
                  label={photo ? t('checklist.retake') : t('checklist.reupload')}
                  icon={<RotateCcw className="size-4" aria-hidden="true" />}
                  accept={photo ? PHOTO_ACCEPT : DOCUMENT_ACCEPT}
                  capture={photo ? 'environment' : undefined}
                  loading={busy}
                  onFiles={(picked) => onRetake(result.file.id, picked.slice(0, 1))}
                />
              }
            >
              <IssueList issues={fails} />
              {warns.length ? <IssueList issues={warns} /> : null}
            </Callout>
          )
        }
        if (warns.length) {
          return (
            <Callout key={result.file.id} tone="info" title={`${t('checklist.received', { name: result.file.filename })} ${t('checklist.qualityWarn')}`}>
              <IssueList issues={warns} />
            </Callout>
          )
        }
        return (
          <Callout key={result.file.id} tone="pass">
            {t('checklist.received', { name: result.file.filename })} {t('checklist.qualityOk')}
          </Callout>
        )
      })}
    </div>
  )
}

export { IssueList }
