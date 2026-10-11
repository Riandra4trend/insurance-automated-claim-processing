import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { useI18n } from '../i18n'

interface FieldShellProps {
  id: string
  label: ReactNode
  hint?: ReactNode
  error?: string | null
  required?: boolean
  optional?: boolean
  children: ReactNode
  className?: string
}

/** Label + control + hint + error, wired with aria-describedby. */
function FieldShell({ id, label, hint, error, required, optional, children, className = '' }: FieldShellProps) {
  const { t } = useI18n()
  return (
    <div className={className}>
      <label htmlFor={id} className="form-label">
        {label}
        {required ? (
          <span className="ml-0.5 text-fail-700" aria-hidden="true">
            *
          </span>
        ) : null}
        {optional ? <span className="ml-1 font-normal text-slate-500">({t('common.optional')})</span> : null}
      </label>
      {children}
      {hint && !error ? (
        <p id={`${id}-hint`} className="mt-1 text-xs text-slate-500">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={`${id}-error`} className="mt-1 text-xs font-medium text-fail-700">
          {error}
        </p>
      ) : null}
    </div>
  )
}

function describedBy(id: string, hint?: ReactNode, error?: string | null): string | undefined {
  if (error) return `${id}-error`
  if (hint) return `${id}-hint`
  return undefined
}

export interface TextFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> {
  label: ReactNode
  hint?: ReactNode
  error?: string | null
  optional?: boolean
  containerClassName?: string
}

export function TextField({ label, hint, error, optional, required, containerClassName, className = '', ...rest }: TextFieldProps) {
  const id = useId()
  return (
    <FieldShell id={id} label={label} hint={hint} error={error} required={required} optional={optional} className={containerClassName}>
      <input id={id} required={required} aria-invalid={error ? true : undefined} aria-describedby={describedBy(id, hint, error)} className={`form-input ${className}`} {...rest} />
    </FieldShell>
  )
}

export interface TextareaFieldProps extends Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'id'> {
  label: ReactNode
  hint?: ReactNode
  error?: string | null
  optional?: boolean
  containerClassName?: string
}

export function TextareaField({ label, hint, error, optional, required, containerClassName, className = '', rows = 4, ...rest }: TextareaFieldProps) {
  const id = useId()
  return (
    <FieldShell id={id} label={label} hint={hint} error={error} required={required} optional={optional} className={containerClassName}>
      <textarea id={id} rows={rows} required={required} aria-invalid={error ? true : undefined} aria-describedby={describedBy(id, hint, error)} className={`form-input ${className}`} {...rest} />
    </FieldShell>
  )
}

export interface SelectOption {
  value: string
  label: string
  disabled?: boolean
}

export interface SelectFieldProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, 'id'> {
  label: ReactNode
  options: SelectOption[]
  hint?: ReactNode
  error?: string | null
  optional?: boolean
  placeholder?: string
  containerClassName?: string
}

export function SelectField({ label, options, hint, error, optional, required, placeholder, containerClassName, className = '', ...rest }: SelectFieldProps) {
  const id = useId()
  return (
    <FieldShell id={id} label={label} hint={hint} error={error} required={required} optional={optional} className={containerClassName}>
      <select id={id} required={required} aria-invalid={error ? true : undefined} aria-describedby={describedBy(id, hint, error)} className={`form-input pr-8 ${className}`} {...rest}>
        {placeholder !== undefined ? <option value="">{placeholder}</option> : null}
        {options.map((o) => (
          <option key={o.value} value={o.value} disabled={o.disabled}>
            {o.label}
          </option>
        ))}
      </select>
    </FieldShell>
  )
}

export interface CheckboxFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id' | 'type'> {
  label: ReactNode
  hint?: ReactNode
  containerClassName?: string
}

export function CheckboxField({ label, hint, containerClassName = '', className = '', ...rest }: CheckboxFieldProps) {
  const id = useId()
  return (
    <div className={`flex items-start gap-2 ${containerClassName}`}>
      <input id={id} type="checkbox" aria-describedby={hint ? `${id}-hint` : undefined} className={`mt-0.5 size-4 shrink-0 rounded border-slate-400 accent-accent-700 ${className}`} {...rest} />
      <div className="text-sm">
        <label htmlFor={id} className="font-medium text-slate-800">
          {label}
        </label>
        {hint ? (
          <p id={`${id}-hint`} className="text-xs text-slate-500">
            {hint}
          </p>
        ) : null}
      </div>
    </div>
  )
}

/** Rupiah amount input: shows thousands separators while typing, reports a number (or null). */
export interface AmountFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id' | 'value' | 'onChange' | 'type'> {
  label: ReactNode
  value: number | null
  onValueChange: (value: number | null) => void
  hint?: ReactNode
  error?: string | null
  optional?: boolean
  containerClassName?: string
}

export function AmountField({ label, value, onValueChange, hint, error, optional, required, containerClassName, className = '', ...rest }: AmountFieldProps) {
  const id = useId()
  const { lang } = useI18n()
  const display = value === null ? '' : new Intl.NumberFormat(lang === 'id' ? 'id-ID' : 'en-US').format(value)
  return (
    <FieldShell id={id} label={label} hint={hint} error={error} required={required} optional={optional} className={containerClassName}>
      <div className="relative">
        <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-sm text-slate-500" aria-hidden="true">
          Rp
        </span>
        <input
          id={id}
          inputMode="numeric"
          autoComplete="off"
          required={required}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy(id, hint, error)}
          className={`form-input pl-9 tabular ${className}`}
          value={display}
          onChange={(e) => {
            const digits = e.target.value.replace(/[^0-9]/g, '')
            onValueChange(digits ? Number(digits) : null)
          }}
          {...rest}
        />
      </div>
    </FieldShell>
  )
}

/** Fieldset with a visible legend (radio groups, grouped checkboxes). */
export function Fieldset({ legend, children, hint, className = '' }: { legend: ReactNode; children: ReactNode; hint?: ReactNode; className?: string }) {
  return (
    <fieldset className={className}>
      <legend className="form-label">{legend}</legend>
      {hint ? <p className="-mt-0.5 mb-2 text-xs text-slate-500">{hint}</p> : null}
      {children}
    </fieldset>
  )
}
