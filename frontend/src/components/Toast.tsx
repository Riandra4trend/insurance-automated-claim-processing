import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react'
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import { isApiError } from '../api/client'
import { useI18n } from '../i18n'

type ToastTone = 'success' | 'error' | 'info' | 'warning'

interface ToastItem {
  id: number
  tone: ToastTone
  message: string
  title?: string
}

interface ToastApi {
  show: (tone: ToastTone, message: string, title?: string) => void
  success: (message: string) => void
  info: (message: string) => void
  warning: (message: string) => void
  /** Accepts an ApiError (bilingual message in the current language) or any error. */
  error: (error: unknown, fallback?: string) => void
}

const ToastContext = createContext<ToastApi | null>(null)

const STYLE: Record<ToastTone, { cls: string; icon: ReactNode }> = {
  success: { cls: 'border-pass-200 bg-white', icon: <CheckCircle2 className="size-5 text-pass-600" aria-hidden="true" /> },
  error: { cls: 'border-fail-200 bg-white', icon: <XCircle className="size-5 text-fail-600" aria-hidden="true" /> },
  info: { cls: 'border-info-200 bg-white', icon: <Info className="size-5 text-info-600" aria-hidden="true" /> },
  warning: { cls: 'border-warn-200 bg-white', icon: <AlertTriangle className="size-5 text-warn-600" aria-hidden="true" /> },
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const { t, lang } = useI18n()
  const [items, setItems] = useState<ToastItem[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => setItems((list) => list.filter((item) => item.id !== id)), [])

  const show = useCallback(
    (tone: ToastTone, message: string, title?: string) => {
      const id = nextId.current++
      setItems((list) => [...list.slice(-3), { id, tone, message, title }])
      window.setTimeout(() => dismiss(id), tone === 'error' ? 9000 : 5000)
    },
    [dismiss],
  )

  const api = useMemo<ToastApi>(
    () => ({
      show,
      success: (message) => show('success', message),
      info: (message) => show('info', message),
      warning: (message) => show('warning', message),
      error: (error, fallback) => show('error', isApiError(error) ? error.text(lang) : fallback ?? t('common.genericError')),
    }),
    [show, t, lang],
  )

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div aria-live="polite" aria-label={t('common.notifications')} className="pointer-events-none fixed inset-x-0 bottom-0 z-50 flex flex-col items-center gap-2 p-4 sm:items-end">
        {items.map((item) => (
          <div
            key={item.id}
            role={item.tone === 'error' ? 'alert' : 'status'}
            className={`pointer-events-auto flex w-full max-w-sm animate-toast-in items-start gap-3 rounded-lg border p-3 shadow-(--shadow-pop) ${STYLE[item.tone].cls}`}
          >
            {STYLE[item.tone].icon}
            <div className="min-w-0 flex-1 text-sm text-slate-800">
              {item.title ? <p className="font-medium">{item.title}</p> : null}
              <p>{item.message}</p>
            </div>
            <button
              type="button"
              onClick={() => dismiss(item.id)}
              className="rounded p-0.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
              aria-label={t('common.dismissNotification')}
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast must be used inside ToastProvider')
  return ctx
}
