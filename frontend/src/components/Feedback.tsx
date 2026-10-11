import { AlertTriangle, CheckCircle2, Info, Loader2, RefreshCw, XCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import { isApiError } from '../api/client'
import { useI18n } from '../i18n'
import { Button } from './Button'

export function Spinner({ label, className = '' }: { label?: string; className?: string }) {
  const { t } = useI18n()
  return (
    <span role="status" className={`inline-flex items-center gap-2 text-sm text-slate-600 ${className}`}>
      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
      {label ? <span>{label}</span> : <span className="sr-only">{t('common.loading')}</span>}
    </span>
  )
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <span aria-hidden="true" className={`block animate-shimmer rounded bg-slate-200 ${className}`} />
}

export function SkeletonLines({ lines = 3 }: { lines?: number }) {
  const { t } = useI18n()
  return (
    <div className="space-y-2" role="status" aria-label={t('common.loading')}>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} className={`h-4 ${i % 3 === 2 ? 'w-2/3' : 'w-full'}`} />
      ))}
    </div>
  )
}

export function SkeletonCard({ rows = 4 }: { rows?: number }) {
  return (
    <div className="card p-4">
      <Skeleton className="mb-4 h-5 w-1/3" />
      <SkeletonLines lines={rows} />
    </div>
  )
}

export function EmptyState({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-slate-300 bg-white px-6 py-10 text-center">
      {icon ? <div className="text-slate-400 [&>svg]:size-8" aria-hidden="true">{icon}</div> : null}
      <p className="font-medium text-slate-800">{title}</p>
      {children ? <div className="max-w-md text-sm text-slate-600">{children}</div> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  )
}

export function ErrorState({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: string }) {
  const { t, lang } = useI18n()
  const message = isApiError(error) ? error.text(lang) : t('common.genericError')
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-lg border border-fail-200 bg-fail-50 p-4 text-sm text-fail-800">
      <div className="flex items-start gap-2">
        <XCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <div>
          <p className="font-medium">{title ?? t('common.errorTitle')}</p>
          <p>{message}</p>
        </div>
      </div>
      {onRetry ? (
        <Button size="sm" onClick={onRetry} icon={<RefreshCw className="size-4" aria-hidden="true" />}>
          {t('common.retry')}
        </Button>
      ) : null}
    </div>
  )
}

export type CalloutTone = 'info' | 'warn' | 'fail' | 'pass'

const CALLOUT: Record<CalloutTone, { cls: string; icon: ReactNode }> = {
  info: { cls: 'border-info-200 bg-info-50 text-info-800', icon: <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" /> },
  warn: { cls: 'border-warn-200 bg-warn-50 text-warn-800', icon: <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" /> },
  fail: { cls: 'border-fail-200 bg-fail-50 text-fail-800', icon: <XCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" /> },
  pass: { cls: 'border-pass-200 bg-pass-50 text-pass-800', icon: <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" /> },
}

/** Inline message block with an icon. Use role="alert" only for errors that need immediate attention. */
export function Callout({ tone = 'info', title, children, action, role, className = '' }: { tone?: CalloutTone; title?: ReactNode; children?: ReactNode; action?: ReactNode; role?: 'alert' | 'status'; className?: string }) {
  const c = CALLOUT[tone]
  return (
    <div role={role} className={`flex items-start gap-2 rounded-md border px-3 py-2 text-sm ${c.cls} ${className}`}>
      {c.icon}
      <div className="min-w-0 flex-1">
        {title ? <p className="font-medium">{title}</p> : null}
        {children ? <div className={title ? 'mt-0.5' : ''}>{children}</div> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  )
}

/** Lists the error message of a failed mutation (ApiError aware). */
export function MutationError({ error }: { error: unknown }) {
  const { t, lang } = useI18n()
  if (!error) return null
  const list = isApiError(error) ? error.errorList : []
  return (
    <Callout tone="fail" role="alert">
      <p>{isApiError(error) ? error.text(lang) : t('common.genericError')}</p>
      {list.length > 1 ? (
        <ul className="mt-1 list-disc pl-5">
          {list.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      ) : null}
    </Callout>
  )
}
