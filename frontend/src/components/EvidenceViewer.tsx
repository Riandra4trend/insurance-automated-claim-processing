import { Camera, ChevronLeft, ChevronRight, Copy, Crosshair, Download, FileText, ImageOff, RotateCcw, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { usePageDetail } from '../api/hooks'
import type { BBox, Bi, ClaimDocument, DamageFinding, ExtractedField, FileView, PageView } from '../api/types'
import { useI18n } from '../i18n'
import { formatConfidence, formatDateTime } from '../lib/format'
import { Badge } from './Badge'
import { BBoxOverlay, isValidBox, type OverlayShape } from './BBoxOverlay'
import { IconButton } from './Button'
import { KeyValue } from './Card'
import { Spinner } from './Feedback'

export interface Highlight {
  pageId: string
  bbox: BBox | null
  label: string
}

export type Zoom = 'fit' | 1 | 2

const SEVERITY_COLOR: Record<string, string> = {
  MINOR: 'var(--color-sev-minor)',
  MODERATE: 'var(--color-sev-moderate)',
  SEVERE: 'var(--color-sev-severe)',
}
const HIGHLIGHT_COLOR = 'var(--color-accent-600)'
const FIELD_COLOR = 'var(--color-info-600)'
const OCR_COLOR = 'var(--color-pass-600)'
const PHOTO_TYPES = new Set(['DAMAGE_PHOTO', 'SCENE_PHOTO'])

export interface EvidenceViewerProps {
  pages: PageView[]
  documents: ClaimDocument[]
  files: FileView[]
  findings: DamageFinding[]
  selectedPageId: string | null
  onSelectPage: (pageId: string) => void
  highlights: Highlight[]
  highlightLabel: string | null
  onClearHighlights: () => void
  docTypeLabels: Record<string, Bi>
  canReclassify: boolean
  reclassifying: boolean
  onReclassify: (pageId: string, docType: string) => void
  /** The page image finished loading (the server audits it as an evidence view). */
  onImageLoad?: (pageId: string) => void
  onImageError?: (pageId: string) => void
}

interface PageGroup {
  key: string
  label: string
  docType: string | null
  duplicate: boolean
  pages: PageView[]
}

/**
 * Evidence viewer (CL-FR-80/81): pages grouped by document, a large page view with zoom, and SVG overlays for
 * extracted-field boxes, damage polygons, the vehicle box, OCR lines and highlighted evidence. Thumbnails are
 * text tiles on purpose: every page image request is audited as "viewed", so images load one at a time.
 */
export function EvidenceViewer(props: EvidenceViewerProps) {
  const { pages, documents, files, findings, selectedPageId, onSelectPage, highlights, highlightLabel, onClearHighlights, docTypeLabels } = props
  const { t, L, c } = useI18n()
  const [zoom, setZoom] = useState<Zoom>('fit')
  const [overlay, setOverlay] = useState({ fields: true, damage: true, vehicle: false, ocr: false })
  const [failed, setFailed] = useState<string | null>(null)
  const [loaded, setLoaded] = useState<string | null>(null)
  const stageRef = useRef<HTMLDivElement>(null)

  const groups = useMemo<PageGroup[]>(() => {
    const byId = new Map(pages.map((p) => [p.id, p]))
    const docGroups: PageGroup[] = []
    const photoGroups = new Map<string, PageGroup>()
    for (const doc of documents) {
      const docPages = doc.page_ids.map((id) => byId.get(id)).filter((p): p is PageView => !!p)
      if (!docPages.length) continue
      const label = doc.label ? L(doc.label) : L(docTypeLabels[doc.doc_type], doc.doc_type)
      if (PHOTO_TYPES.has(doc.doc_type)) {
        const existing = photoGroups.get(doc.doc_type)
        if (existing) existing.pages.push(...docPages)
        else photoGroups.set(doc.doc_type, { key: doc.doc_type, label, docType: doc.doc_type, duplicate: false, pages: [...docPages] })
      } else {
        docGroups.push({ key: doc.id, label, docType: doc.doc_type, duplicate: doc.status === 'DUPLICATE', pages: docPages })
      }
    }
    const result = [...docGroups, ...photoGroups.values()]
    const assigned = new Set(result.flatMap((g) => g.pages.map((p) => p.id)))
    const rest = pages.filter((p) => !assigned.has(p.id))
    if (rest.length) result.push({ key: 'other', label: t('ev.otherPages'), docType: null, duplicate: false, pages: rest })
    return result
  }, [pages, documents, docTypeLabels, L, t])

  const ordered = useMemo(() => groups.flatMap((g) => g.pages), [groups])
  const index = ordered.findIndex((p) => p.id === selectedPageId)
  const page = index >= 0 ? ordered[index] : null
  const highlightPages = new Set(highlights.map((h) => h.pageId))
  const file = page ? files.find((f) => f.id === page.file_id) : undefined
  const docOfPage = page ? documents.find((d) => d.id === page.document_id) : undefined
  const pageFields: ExtractedField[] = page ? (docOfPage?.fields ?? []).filter((f) => f.page_id === page.id && isValidBox(f.bbox)) : []
  const ocr = usePageDetail(page?.id, overlay.ocr && !!page && !page.is_photo)

  useEffect(() => {
    setFailed(null)
  }, [selectedPageId])

  // Bring the viewer into view when evidence is highlighted from the right-hand panel (stacked layout on small screens).
  useEffect(() => {
    if (!highlights.length || !stageRef.current) return
    const rect = stageRef.current.getBoundingClientRect()
    if (rect.top < 0 || rect.top > window.innerHeight * 0.6) stageRef.current.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [highlights])

  function go(delta: number) {
    if (!ordered.length) return
    const next = index < 0 ? 0 : Math.max(0, Math.min(ordered.length - 1, index + delta))
    onSelectPage(ordered[next].id)
  }

  function onStageKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'ArrowRight') {
      event.preventDefault()
      go(1)
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault()
      go(-1)
    }
  }

  const shapes: OverlayShape[] = []
  if (page) {
    if (overlay.vehicle && isValidBox(page.vehicle_bbox)) shapes.push({ id: 'vehicle', bbox: page.vehicle_bbox, color: 'var(--color-slate-100)', dashed: true, fillOpacity: 0, title: t('photo.vehicle') })
    if (overlay.ocr && ocr.data) {
      for (const line of ocr.data.ocr_lines) shapes.push({ id: `ocr-${line.id}`, bbox: line.bbox, color: OCR_COLOR, fillOpacity: 0.04, title: line.text })
    }
    if (overlay.fields) {
      for (const field of pageFields) shapes.push({ id: `field-${field.id}`, bbox: field.bbox, color: FIELD_COLOR, fillOpacity: 0.05, title: `${L(field.label)}: ${String(field.value ?? '')}` })
    }
    if (overlay.damage) {
      for (const f of findings.filter((x) => x.page_id === page.id)) {
        const rejected = f.status === 'REJECTED'
        const text = `${L(f.part_label)} · ${L(f.damage_label)} · ${c('damageSeverity', f.severity)}`
        shapes.push({
          id: `dmg-${f.id}`,
          bbox: f.bbox,
          polygon: f.polygon,
          color: rejected ? 'var(--color-slate-400)' : SEVERITY_COLOR[f.severity ?? ''] ?? 'var(--color-sev-moderate)',
          dashed: rejected,
          label: rejected ? undefined : `${L(f.part_label)} · ${c('damageSeverity', f.severity)}`,
          title: text,
        })
      }
    }
    highlights
      .filter((h) => h.pageId === page.id && isValidBox(h.bbox))
      .forEach((h, i) => shapes.push({ id: `hl-${i}`, bbox: h.bbox, color: HIGHLIGHT_COLOR, emphasis: true, label: h.label, title: h.label }))
  }

  const naturalWidth = page?.width ?? undefined
  const imgStyle = zoom === 'fit' || !naturalWidth ? undefined : { width: `${naturalWidth * zoom}px`, maxWidth: 'none' }
  const imgClass = zoom === 'fit' ? 'block h-auto max-h-[62vh] w-auto max-w-full' : 'block h-auto max-w-none'

  return (
    <div className="flex min-h-0 flex-col gap-3">
      {/* page tiles grouped by document */}
      <nav aria-label={t('wb.evidence')} className="relative max-h-60 overflow-y-auto rounded-lg border border-slate-200 bg-white p-2">
        {groups.length === 0 ? <p className="p-2 text-sm text-slate-500">{t('ev.noPages')}</p> : null}
        <ul className="flex flex-wrap gap-x-4 gap-y-2">
          {groups.map((group) => (
            <li key={group.key}>
              <div className="mb-1 flex flex-wrap items-center gap-1.5 px-1">
                <span className="text-xs font-semibold text-slate-700">{group.label}</span>
                {group.duplicate ? <Badge tone="warn" icon={<Copy />}>{t('ev.duplicate')}</Badge> : null}
              </div>
              <ul className="flex flex-wrap gap-1.5">
                {group.pages.map((p) => {
                  const selected = p.id === selectedPageId
                  const pageNo = ordered.indexOf(p) + 1
                  const sub = p.is_photo ? (p.viewpoint ? c('viewpoint', p.viewpoint) : t('ev.page', { n: p.page_index + 1 })) : t('ev.page', { n: p.page_index + 1 })
                  return (
                    <li key={p.id}>
                      <button
                        type="button"
                        onClick={() => onSelectPage(p.id)}
                        aria-current={selected ? 'true' : undefined}
                        title={`${group.label} — ${sub}`}
                        className={`relative flex h-14 w-24 flex-col items-start justify-between rounded-md border px-2 py-1.5 text-left text-[11px] leading-tight transition-colors ${
                          selected ? 'border-accent-600 bg-accent-50 ring-2 ring-accent-600' : 'border-slate-200 bg-slate-50 hover:border-slate-400 hover:bg-white'
                        }`}
                      >
                        <span className="flex w-full items-center justify-between gap-1 text-slate-500">
                          {p.is_photo ? <Camera className="size-3.5" aria-hidden="true" /> : <FileText className="size-3.5" aria-hidden="true" />}
                          <span className="tabular">#{pageNo}</span>
                        </span>
                        <span className="w-full truncate font-medium text-slate-800">{sub}</span>
                        <span className="absolute -top-1 -right-1 flex gap-0.5">
                          {highlightPages.has(p.id) ? (
                            <span className="flex size-3 rounded-full bg-accent-600 ring-2 ring-white" title={t('ev.highlighting', { label: highlightLabel ?? '' })}>
                              <span className="sr-only">{t('ev.highlighting', { label: highlightLabel ?? '' })}</span>
                            </span>
                          ) : null}
                          {p.needs_retake ? (
                            <span className="flex size-4 items-center justify-center rounded-full bg-warn-500 text-white ring-2 ring-white" title={t('ev.needsRetake')}>
                              <RotateCcw className="size-2.5" aria-hidden="true" />
                              <span className="sr-only">{t('ev.needsRetake')}</span>
                            </span>
                          ) : null}
                          {p.duplicate_of_page_id ? (
                            <span className="flex size-4 items-center justify-center rounded-full bg-warn-600 text-white ring-2 ring-white" title={t('ev.duplicate')}>
                              <Copy className="size-2.5" aria-hidden="true" />
                              <span className="sr-only">{t('ev.duplicate')}</span>
                            </span>
                          ) : null}
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </li>
          ))}
        </ul>
      </nav>

      {highlights.length ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-accent-200 bg-accent-50 px-3 py-2 text-sm text-accent-900" role="status">
          <span className="flex min-w-0 items-center gap-1.5">
            <Crosshair className="size-4 shrink-0" aria-hidden="true" />
            <span className="truncate">{t('ev.highlighting', { label: highlightLabel ?? '' })}</span>
            {highlightPages.size > 1 ? <span className="text-xs text-accent-800">· {t('ev.evidenceElsewhere')}</span> : null}
          </span>
          <button type="button" onClick={onClearHighlights} className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium hover:bg-accent-100">
            <X className="size-3.5" aria-hidden="true" />
            {t('ev.clearHighlight')}
          </button>
        </div>
      ) : null}

      {page ? (
        <div className="flex min-h-0 flex-col rounded-lg border border-slate-200 bg-white">
          {/* toolbar */}
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 px-3 py-2">
            <div className="flex items-center gap-1">
              <IconButton label={t('ev.prev')} icon={<ChevronLeft className="size-4" aria-hidden="true" />} onClick={() => go(-1)} disabled={index <= 0} />
              <span className="text-xs text-slate-600 tabular">{t('ev.pageOf', { n: index + 1, total: ordered.length })}</span>
              <IconButton label={t('ev.next')} icon={<ChevronRight className="size-4" aria-hidden="true" />} onClick={() => go(1)} disabled={index >= ordered.length - 1} />
            </div>
            <div role="group" aria-label={t('ev.zoom')} className="inline-flex overflow-hidden rounded-md border border-slate-300">
              {(['fit', 1, 2] as Zoom[]).map((z) => (
                <button
                  key={String(z)}
                  type="button"
                  aria-pressed={zoom === z}
                  onClick={() => setZoom(z)}
                  className={`px-2.5 py-1 text-xs font-medium ${zoom === z ? 'bg-slate-800 text-white' : 'bg-white text-slate-700 hover:bg-slate-100'}`}
                >
                  {z === 'fit' ? t('ev.zoomFit') : `${z * 100}%`}
                </button>
              ))}
            </div>
            <fieldset className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-700">
              <legend className="sr-only">{t('ev.overlays')}</legend>
              {!page.is_photo ? <OverlayToggle label={t('ev.overlay.fields')} checked={overlay.fields} onChange={(v) => setOverlay((o) => ({ ...o, fields: v }))} /> : null}
              {page.is_photo ? <OverlayToggle label={t('ev.overlay.damage')} checked={overlay.damage} onChange={(v) => setOverlay((o) => ({ ...o, damage: v }))} /> : null}
              {page.is_photo && page.vehicle_bbox ? <OverlayToggle label={t('ev.overlay.vehicle')} checked={overlay.vehicle} onChange={(v) => setOverlay((o) => ({ ...o, vehicle: v }))} /> : null}
              {!page.is_photo ? <OverlayToggle label={t('ev.overlay.ocr')} checked={overlay.ocr} onChange={(v) => setOverlay((o) => ({ ...o, ocr: v }))} /> : null}
            </fieldset>
            <div className="ml-auto flex flex-wrap items-center gap-2">
              <label className="sr-only" htmlFor={`reclass-${page.id}`}>
                {t('ev.docType')}
              </label>
              <select
                id={`reclass-${page.id}`}
                className="form-input h-8 w-auto py-0 text-xs"
                value={page.page_class ?? ''}
                disabled={!props.canReclassify || props.reclassifying}
                title={t('ev.docType')}
                onChange={(e) => props.onReclassify(page.id, e.target.value)}
              >
                {!page.page_class ? <option value="">{t('common.unknown')}</option> : null}
                {Object.entries(docTypeLabels).map(([code, label]) => (
                  <option key={code} value={code}>
                    {L(label)}
                  </option>
                ))}
              </select>
              {file ? (
                <a href={file.download_url} target="_blank" rel="noreferrer" className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 px-2 text-xs font-medium text-slate-700 hover:bg-slate-50" title={file.filename}>
                  <Download className="size-3.5" aria-hidden="true" />
                  {t('ev.download')}
                </a>
              ) : null}
            </div>
          </div>
          <p className="px-3 pt-2 text-xs text-slate-500">
            {page.class_confidence !== null ? t('ev.classification', { conf: formatConfidence(page.class_confidence), source: page.class_source ?? '—' }) : null}
            {overlay.ocr && ocr.isFetching ? <Spinner className="ml-2 text-xs" label={t('ev.ocrLoading')} /> : null}
          </p>

          {/* page image + overlays */}
          <div ref={stageRef} tabIndex={0} onKeyDown={onStageKey} aria-label={t('ev.pageOf', { n: index + 1, total: ordered.length })} className="relative m-3 max-h-[70vh] overflow-auto rounded-md bg-slate-800 p-2">
            {failed === page.id || !page.image_url ? (
              <div className="flex h-60 flex-col items-center justify-center gap-2 text-sm text-slate-200">
                <ImageOff className="size-8" aria-hidden="true" />
                {t('ev.imageError')}
              </div>
            ) : (
              <div className={zoom === 'fit' ? 'flex justify-center' : ''}>
                <div className="relative inline-block">
                  <img
                    key={page.id}
                    src={page.image_url}
                    alt={`${docOfPage?.label ? L(docOfPage.label) : L(docTypeLabels[page.page_class ?? ''], page.page_class ?? '')} — ${t('ev.page', { n: page.page_index + 1 })}`}
                    className={imgClass}
                    style={imgStyle}
                    draggable={false}
                    onLoad={() => {
                      setLoaded(page.id)
                      props.onImageLoad?.(page.id)
                    }}
                    onError={() => {
                      setFailed(page.id)
                      props.onImageError?.(page.id)
                    }}
                  />
                  {loaded === page.id ? <BBoxOverlay shapes={shapes} /> : null}
                </div>
              </div>
            )}
          </div>

          {page.is_photo ? <PhotoPanel page={page} /> : null}
        </div>
      ) : groups.length ? (
        <div className="flex h-48 items-center justify-center rounded-lg border border-dashed border-slate-300 bg-white p-4 text-center text-sm text-slate-600">
          <div>
            <p>{t('ev.selectPage')}</p>
            <p className="mt-1 text-xs text-slate-500">{t('ev.viewHint')}</p>
          </div>
        </div>
      ) : null}
    </div>
  )
}

function OverlayToggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <label className="inline-flex items-center gap-1">
      <input type="checkbox" className="size-3.5 accent-accent-700" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}

/** Photo analysis: viewpoint, vehicle, plate, colour and EXIF capture details (CL-FR-40). */
function PhotoPanel({ page }: { page: PageView }) {
  const { t, c, lang } = useI18n()
  const exif = page.exif ?? {}
  const yesNo = (v: boolean | null | undefined) => (v === null || v === undefined ? '—' : v ? t('common.yes') : t('common.no'))
  return (
    <div className="border-t border-slate-200 px-3 py-3">
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-slate-600 uppercase">{t('photo.title')}</h3>
      <KeyValue
        columns={3}
        items={[
          {
            label: t('photo.viewpoint'),
            value: page.viewpoint ? `${c('viewpoint', page.viewpoint)}${page.viewpoint_confidence !== null ? ` (${formatConfidence(page.viewpoint_confidence)})` : ''}${page.viewpoint_source ? ` · ${page.viewpoint_source}` : ''}` : '—',
          },
          { label: t('photo.vehicle'), value: yesNo(page.vehicle_detected) },
          { label: t('photo.plate'), value: page.plate_text ? `${page.plate_text}${page.plate_confidence !== null ? ` (${formatConfidence(page.plate_confidence)})` : ''}` : '—' },
          { label: t('photo.chassis'), value: page.chassis_text ?? '—', hidden: !page.chassis_text },
          { label: t('photo.color'), value: page.dominant_color ? c('color', page.dominant_color) : '—' },
          { label: t('photo.captured'), value: exif.present === false ? t('photo.noExif') : formatDateTime(exif.datetime_original, lang) },
          { label: t('photo.gps'), value: exif.gps ? `${exif.gps.lat.toFixed(5)}, ${exif.gps.lon.toFixed(5)}` : '—' },
          { label: t('photo.device'), value: [exif.make, exif.model].filter(Boolean).join(' ') || '—' },
          {
            label: t('photo.software'),
            value:
              exif.edited || exif.editing_tool ? (
                <Badge tone="fail">{`${t('photo.edited')}: ${exif.editing_tool ?? exif.software ?? '—'}`}</Badge>
              ) : (
                <span>
                  {exif.software ?? '—'} <span className="text-xs text-slate-500">({t('photo.notEdited')})</span>
                </span>
              ),
          },
        ]}
      />
    </div>
  )
}
