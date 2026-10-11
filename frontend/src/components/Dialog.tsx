import { X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type ReactNode, type RefObject } from 'react'
import { useI18n } from '../i18n'
import { Button, IconButton, type ButtonVariant } from './Button'
import { MutationError } from './Feedback'

const FOCUSABLE = 'input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])'

export interface DialogProps {
  open: boolean
  onClose: () => void
  title: ReactNode
  description?: ReactNode
  children?: ReactNode
  footer?: ReactNode
  size?: 'sm' | 'md' | 'lg' | 'xl'
  /** Escape / close button allowed (disable while a request is running). */
  dismissible?: boolean
  initialFocusRef?: RefObject<HTMLElement | null>
}

const WIDTH = { sm: 'max-w-md', md: 'max-w-lg', lg: 'max-w-2xl', xl: 'max-w-4xl' }

/**
 * Modal dialog on the native <dialog> element: the rest of the page is inert, Escape closes it, focus moves to
 * the first form control (or initialFocusRef) and returns to the opener on close. Content unmounts when closed,
 * so forms start fresh each time.
 */
export function Dialog(props: DialogProps) {
  if (!props.open) return null
  return <DialogInner {...props} />
}

function DialogInner({ onClose, title, description, children, footer, size = 'md', dismissible = true, initialFocusRef }: DialogProps) {
  const { t } = useI18n()
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const descId = useId()

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    if (!dialog.open) dialog.showModal()
    const target = initialFocusRef?.current ?? dialog.querySelector<HTMLElement>(`[data-dialog-body] :is(${FOCUSABLE})`) ?? dialog.querySelector<HTMLElement>(FOCUSABLE)
    target?.focus()
    return () => {
      if (dialog.open) dialog.close()
      if (opener && document.contains(opener)) opener.focus()
    }
  }, [])

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={description ? descId : undefined}
      onCancel={(event) => {
        event.preventDefault()
        if (dismissible) onClose()
      }}
      className={`m-auto w-[calc(100%-2rem)] ${WIDTH[size]} max-h-[calc(100dvh-2rem)] overflow-hidden rounded-xl border border-slate-200 bg-white p-0 text-slate-900 shadow-(--shadow-pop)`}
    >
      <div className="flex max-h-[calc(100dvh-2rem)] flex-col">
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-5 py-4">
          <div className="min-w-0">
            <h2 id={titleId} className="text-base font-semibold text-slate-900">
              {title}
            </h2>
            {description ? (
              <div id={descId} className="mt-1 text-sm text-slate-600">
                {description}
              </div>
            ) : null}
          </div>
          <IconButton label={t('common.close')} icon={<X className="size-5" aria-hidden="true" />} onClick={onClose} disabled={!dismissible} className="-mt-1 -mr-2" />
        </div>
        <div data-dialog-body="" className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {children}
        </div>
        {footer ? <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3">{footer}</div> : null}
      </div>
    </dialog>
  )
}

export interface ConfirmDialogProps {
  open: boolean
  onClose: () => void
  title: ReactNode
  children?: ReactNode
  confirmLabel: string
  confirmVariant?: ButtonVariant
  onConfirm: () => Promise<unknown> | void
}

/** Confirmation with its own pending/error state; closes after onConfirm resolves. */
export function ConfirmDialog({ open, onClose, title, children, confirmLabel, confirmVariant = 'primary', onConfirm }: ConfirmDialogProps) {
  const { t } = useI18n()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    if (!open) {
      setPending(false)
      setError(null)
    }
  }, [open])

  async function confirm() {
    setPending(true)
    setError(null)
    try {
      await onConfirm()
      onClose()
    } catch (e) {
      setError(e)
    } finally {
      setPending(false)
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      size="sm"
      dismissible={!pending}
      footer={
        <>
          <Button onClick={onClose} disabled={pending}>
            {t('common.cancel')}
          </Button>
          <Button variant={confirmVariant} onClick={confirm} loading={pending}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="space-y-3 text-sm text-slate-700">
        {children}
        {error ? <MutationError error={error} /> : null}
      </div>
    </Dialog>
  )
}
