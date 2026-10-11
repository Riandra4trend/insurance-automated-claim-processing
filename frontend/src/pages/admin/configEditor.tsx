import { History } from 'lucide-react'
import { useEffect, useState } from 'react'
import { isApiError } from '../../api/client'
import { useConfigVersion, useConfigVersions, useCreateDraft, usePublishVersion, useTestVersion } from '../../api/hooks'
import type { ConfigKind, ConfigVersion, TestReport } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Callout } from '../../components/Feedback'
import { StatusBadge } from '../../components/StatusBadge'
import { useI18n } from '../../i18n'
import { formatDateTime } from '../../lib/format'
import { prettyJson } from '../../lib/download'

/**
 * Versioned configuration (RULE / CHECKLIST / SETTINGS): list versions, pick one (published by default),
 * save a new draft, run its tests and publish it. Publishing failures carry details.errors (422).
 */
export function useVersionedConfig<C>(kind: ConfigKind, key: string | undefined) {
  const versions = useConfigVersions<C>(kind, key)
  const [selected, setSelected] = useState<number | null>(null)
  useEffect(() => setSelected(null), [key])
  const items = versions.data?.items ?? []
  const published = items.find((v) => v.status === 'PUBLISHED') ?? null
  const latest = items[0] ?? null
  const current = selected ?? published?.version ?? latest?.version ?? null
  const version = useConfigVersion<C>(kind, key, current)
  const createDraft = useCreateDraft<C>(kind, key ?? '')
  const publish = usePublishVersion<C>(kind, key ?? '')
  const test = useTestVersion(kind, key ?? '')
  return { versions, items, published, latest, current, select: setSelected, version, createDraft, publish, test }
}

/** Errors from a failed publish (422 details.errors) or from a version's stored test report. */
export function ValidationErrors({ error, report }: { error?: unknown; report?: TestReport | null }) {
  const { t, lang } = useI18n()
  const list = isApiError(error) ? error.errorList : report?.errors ?? []
  if (!list.length && !(isApiError(error) && error.code !== 'CONFIG_INVALID')) return null
  return (
    <Callout tone="fail" role="alert" title={t('re.validationErrors')}>
      {list.length ? (
        <ul className="list-disc space-y-0.5 pl-5">
          {list.map((e, i) => (
            <li key={i} className="font-mono text-xs break-words">
              {e}
            </li>
          ))}
        </ul>
      ) : isApiError(error) ? (
        <p>{error.text(lang)}</p>
      ) : null}
    </Callout>
  )
}

export function TestReportView({ report }: { report: TestReport | null | undefined }) {
  const { t } = useI18n()
  if (!report || report.total === undefined) return null
  return (
    <div className="space-y-2">
      <p className="flex items-center gap-2 text-sm font-medium">
        <Badge tone={report.passed ? 'pass' : 'fail'}>{report.passed ? t('re.pass') : t('re.fail')}</Badge>
        {t('re.testsPassed', { passed: (report.results ?? []).filter((r) => r.passed).length, total: report.total })}
      </p>
      <ul className="space-y-1.5">
        {(report.results ?? []).map((result, i) => (
          <li key={`${result.name}-${i}`} className={`rounded-md border p-2 text-xs ${result.passed ? 'border-pass-200 bg-pass-50' : 'border-fail-200 bg-fail-50'}`}>
            <p className="flex items-center gap-2 font-medium text-slate-900">
              <Badge tone={result.passed ? 'pass' : 'fail'}>{result.passed ? t('re.pass') : t('re.fail')}</Badge>
              {result.name ?? `#${i + 1}`}
            </p>
            {result.error ? <p className="mt-1 font-mono text-fail-800">{result.error}</p> : null}
            {result.actual !== undefined ? (
              <details className="mt-1">
                <summary className="cursor-pointer text-slate-600">{t('re.actual')}</summary>
                <pre className="mt-1 max-h-48 overflow-auto rounded bg-white p-2 font-mono">{prettyJson(result.actual)}</pre>
              </details>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  )
}

export function VersionHistory<C>({ items, current, onLoad }: { items: ConfigVersion<C>[]; current: number | null; onLoad: (version: number) => void }) {
  const { t, lang } = useI18n()
  if (!items.length) return <p className="text-sm text-slate-600">{t('re.noVersions')}</p>
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((v) => (
        <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium">{t('common.version', { v: v.version })}</span>
              <StatusBadge kind="config" value={v.status} />
              {v.version === current ? <Badge tone="accent">{t('re.current')}</Badge> : null}
            </p>
            <p className="text-xs text-slate-500">
              {formatDateTime(v.created_at, lang)}
              {v.notes ? ` · ${t('re.notes', { notes: v.notes })}` : ''}
            </p>
          </div>
          {v.version !== current ? (
            <Button size="sm" icon={<History className="size-3.5" aria-hidden="true" />} onClick={() => onLoad(v.version)} aria-label={t('re.loadVersion', { v: v.version })}>
              {t('re.load')}
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  )
}
