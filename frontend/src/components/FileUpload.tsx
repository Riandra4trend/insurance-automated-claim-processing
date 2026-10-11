import { useId, useRef, type ReactNode } from 'react'
import { useI18n } from '../i18n'
import { Button, type ButtonSize, type ButtonVariant } from './Button'

export const DOCUMENT_ACCEPT = '.pdf,.jpg,.jpeg,.png,.heic,application/pdf,image/jpeg,image/png,image/heic'
export const PHOTO_ACCEPT = 'image/*'

export interface FileUploadProps {
  label: string
  onFiles: (files: File[]) => void
  accept?: string
  /** "environment" opens the rear camera on phones. */
  capture?: 'environment' | 'user'
  multiple?: boolean
  disabled?: boolean
  loading?: boolean
  icon?: ReactNode
  variant?: ButtonVariant
  size?: ButtonSize
  className?: string
  /** Extra accessible description (e.g. the checklist item the upload is for). */
  describedBy?: string
}

/** A real button that opens the file picker / camera; the input itself stays hidden but labelled. */
export function FileUpload({ label, onFiles, accept = DOCUMENT_ACCEPT, capture, multiple, disabled, loading, icon, variant = 'secondary', size = 'sm', className, describedBy }: FileUploadProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  return (
    <>
      <input
        ref={inputRef}
        type="file"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        accept={accept}
        capture={capture}
        multiple={multiple}
        disabled={disabled || loading}
        onChange={(event) => {
          const files = Array.from(event.target.files ?? [])
          event.target.value = ''
          if (files.length) onFiles(files)
        }}
      />
      <Button
        variant={variant}
        size={size}
        icon={icon}
        loading={loading}
        disabled={disabled}
        className={className}
        aria-describedby={describedBy}
        onClick={() => inputRef.current?.click()}
      >
        {label}
      </Button>
    </>
  )
}

export interface FilePickerProps {
  label: string
  accept?: string
  file: File | null
  onChange: (file: File | null) => void
  required?: boolean
  error?: string | null
}

/** Labelled single-file picker for forms (translated button text and chosen file name, unlike the native input). */
export function FilePicker({ label, accept, file, onChange, required, error }: FilePickerProps) {
  const { t } = useI18n()
  const inputRef = useRef<HTMLInputElement>(null)
  const id = useId()
  return (
    <div>
      <span id={`${id}-label`} className="form-label">
        {label}
        {required ? (
          <span className="ml-0.5 text-fail-700" aria-hidden="true">
            *
          </span>
        ) : null}
      </span>
      <input
        ref={inputRef}
        id={id}
        type="file"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        accept={accept}
        onChange={(event) => {
          onChange(event.target.files?.[0] ?? null)
          event.target.value = ''
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" aria-labelledby={`${id}-label ${id}-btn`} id={`${id}-btn`} aria-describedby={`${id}-name`} onClick={() => inputRef.current?.click()}>
          {t('file.choose')}
        </Button>
        <span id={`${id}-name`} className={`min-w-0 truncate text-sm ${file ? 'text-slate-800' : 'text-slate-500'}`}>
          {file ? file.name : t('file.none')}
        </span>
      </div>
      {error ? <p className="mt-1 text-xs font-medium text-fail-700">{error}</p> : null}
    </div>
  )
}
