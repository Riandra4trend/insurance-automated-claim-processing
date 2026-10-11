import { UserPlus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { isApiError } from '../api/client'
import { useRegister } from '../api/hooks'
import { Button } from '../components/Button'
import { Callout } from '../components/Feedback'
import { TextField } from '../components/Field'
import { useToast } from '../components/Toast'
import { useI18n } from '../i18n'
import { useDocumentTitle } from '../lib/hooks'
import { useAuth } from './AuthContext'
import { FullPageSpinner } from './guards'
import { AuthLayout } from './LoginPage'
import { landingPath } from './roles'

interface Form {
  full_name: string
  policy_number: string
  nik: string
  phone: string
  email: string
  username: string
  password: string
  confirm: string
}

const EMPTY: Form = { full_name: '', policy_number: '', nik: '', phone: '', email: '', username: '', password: '', confirm: '' }

/** Policyholder self-registration: the NIK must match the insured on the policy (checked server-side). */
export function RegisterPage() {
  const { t, lang } = useI18n()
  const { status, user, config, acceptLogin } = useAuth()
  const register = useRegister()
  const navigate = useNavigate()
  const toast = useToast()
  const [form, setForm] = useState<Form>(EMPTY)
  const [touched, setTouched] = useState(false)
  useDocumentTitle(t('register.title'), t('app.name'))

  if (status === 'loading') return <FullPageSpinner />
  if (status === 'authenticated' && user) return <Navigate to={landingPath(user)} replace />

  const set = (key: keyof Form) => (event: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: event.target.value }))
  const nikDigits = form.nik.replace(/\D/g, '')
  const errors: Partial<Record<keyof Form, string>> = {}
  if (!form.full_name.trim()) errors.full_name = t('common.fieldRequired')
  if (!form.policy_number.trim()) errors.policy_number = t('common.fieldRequired')
  if (nikDigits.length !== 16) errors.nik = t('register.nikInvalid')
  if (!/^[a-zA-Z0-9._-]{3,60}$/.test(form.username)) errors.username = t('register.usernameHint')
  if (form.password.length < 8) errors.password = t('register.passwordHint')
  if (form.confirm !== form.password) errors.confirm = t('register.passwordMismatch')
  const show = (key: keyof Form) => (touched ? errors[key] : undefined)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (Object.keys(errors).length) return
    try {
      const response = await register.mutateAsync({
        username: form.username.trim(),
        password: form.password,
        full_name: form.full_name.trim(),
        policy_number: form.policy_number.trim(),
        nik: nikDigits,
        phone: form.phone.trim() || undefined,
        email: form.email.trim() || undefined,
      })
      acceptLogin(response)
      toast.success(t('register.success', { name: response.user.full_name }))
      navigate(landingPath(response.user), { replace: true })
    } catch {
      /* shown below */
    }
  }

  if (config?.mode === 'keycloak') {
    return (
      <AuthLayout>
        <div className="card w-full max-w-md p-6">
          <h1 className="text-xl font-semibold">{t('register.title')}</h1>
          <Callout tone="info" className="mt-4">
            {t('register.keycloak')}
          </Callout>
          <p className="mt-4 text-sm">
            <Link to="/login" className="link">
              {t('login.title')}
            </Link>
          </p>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout>
      <form className="card w-full max-w-lg space-y-4 p-6" onSubmit={onSubmit} noValidate>
        <div>
          <h1 className="text-xl font-semibold text-slate-900">{t('register.title')}</h1>
          <p className="mt-1 text-sm text-slate-600">{t('register.subtitle')}</p>
        </div>
        <TextField label={t('register.fullName')} autoComplete="name" value={form.full_name} onChange={set('full_name')} required error={show('full_name')} />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <TextField label={t('register.policyNumber')} value={form.policy_number} onChange={set('policy_number')} required error={show('policy_number')} placeholder="MV-2026-000101" autoCapitalize="characters" />
          <TextField label={t('register.nik')} inputMode="numeric" value={form.nik} onChange={set('nik')} required error={show('nik')} maxLength={20} />
          <TextField label={t('register.phone')} type="tel" autoComplete="tel" value={form.phone} onChange={set('phone')} optional />
          <TextField label={t('register.email')} type="email" autoComplete="email" value={form.email} onChange={set('email')} optional />
        </div>
        <TextField label={t('register.username')} autoComplete="username" value={form.username} onChange={set('username')} required hint={t('register.usernameHint')} error={show('username')} autoCapitalize="none" spellCheck={false} />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <TextField label={t('register.password')} type="password" autoComplete="new-password" value={form.password} onChange={set('password')} required hint={t('register.passwordHint')} error={show('password')} />
          <TextField label={t('register.passwordConfirm')} type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} required error={show('confirm')} />
        </div>
        {register.error ? (
          <Callout tone="fail" role="alert">
            {isApiError(register.error) ? register.error.text(lang) : t('common.genericError')}
          </Callout>
        ) : null}
        <Button type="submit" variant="primary" className="w-full" loading={register.isPending} icon={<UserPlus className="size-4" aria-hidden="true" />}>
          {t('register.submit')}
        </Button>
        <p className="text-center text-sm text-slate-600">
          {t('register.haveAccount')}{' '}
          <Link to="/login" className="link">
            {t('login.title')}
          </Link>
        </p>
      </form>
    </AuthLayout>
  )
}
