import { Loader2 } from 'lucide-react'
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router-dom'

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'success'
export type ButtonSize = 'sm' | 'md'

const VARIANT: Record<ButtonVariant, string> = {
  primary: 'bg-accent-700 text-white hover:bg-accent-800 disabled:bg-accent-300 border border-transparent',
  secondary: 'bg-white text-slate-800 border border-slate-300 hover:bg-slate-50 disabled:text-slate-400 disabled:bg-slate-50',
  ghost: 'bg-transparent text-slate-700 border border-transparent hover:bg-slate-100 disabled:text-slate-400',
  danger: 'bg-fail-700 text-white hover:bg-fail-800 disabled:bg-fail-200 border border-transparent',
  success: 'bg-pass-700 text-white hover:bg-pass-800 disabled:bg-pass-200 border border-transparent',
}

const SIZE: Record<ButtonSize, { base: string; padding: string; square: string }> = {
  sm: { base: 'h-8 text-xs gap-1.5', padding: 'px-2.5', square: 'w-8' },
  md: { base: 'h-10 text-sm gap-2', padding: 'px-4', square: 'w-10' },
}

/** Button look; `iconOnly` gives a square button without horizontal padding (so the icon keeps its size). */
export function buttonClasses(variant: ButtonVariant = 'secondary', size: ButtonSize = 'md', extra = '', iconOnly = false): string {
  const s = SIZE[size]
  return `inline-flex shrink-0 items-center justify-center rounded-md font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed [&_svg]:shrink-0 ${VARIANT[variant]} ${s.base} ${iconOnly ? s.square : s.padding} ${extra}`
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
  icon?: ReactNode
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'secondary', size = 'md', loading = false, icon, className = '', children, disabled, type = 'button', ...rest },
  ref,
) {
  return (
    <button ref={ref} type={type} className={buttonClasses(variant, size, className)} disabled={disabled || loading} aria-busy={loading || undefined} {...rest}>
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : icon}
      {children}
    </button>
  )
})

export interface ButtonLinkProps extends LinkProps {
  variant?: ButtonVariant
  size?: ButtonSize
  icon?: ReactNode
}

export function ButtonLink({ variant = 'secondary', size = 'md', icon, className = '', children, ...rest }: ButtonLinkProps) {
  return (
    <Link className={buttonClasses(variant, size, className)} {...rest}>
      {icon}
      {children}
    </Link>
  )
}

export interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children'> {
  /** Accessible name (also shown as tooltip). */
  label: string
  icon: ReactNode
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
}

export function IconButton({ label, icon, variant = 'ghost', size = 'sm', loading, className = '', type = 'button', disabled, ...rest }: IconButtonProps) {
  return (
    <button type={type} aria-label={label} title={label} className={buttonClasses(variant, size, className, true)} disabled={disabled || loading} {...rest}>
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : icon}
    </button>
  )
}
