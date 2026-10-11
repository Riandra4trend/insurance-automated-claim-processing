import { KeyRound, LogIn, ShieldCheck, UserRound } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { isApiError } from '../api/client'
import type { Role } from '../api/types'
import { Button } from '../components/Button'
import { Callout } from '../components/Feedback'
import { TextField } from '../components/Field'
import { LanguageToggle } from '../components/Layout'
import { useI18n } from '../i18n'
import { useDocumentTitle } from '../lib/hooks'
import { useAuth } from './AuthContext'
import { FullPageSpinner } from './guards'
import { landingPath } from './roles'

const DEMO_PASSWORD = 'demo1234'

/** Seeded demo accounts (backend app/seed.py); shown only outside production. */
const DEMO_ACCOUNTS: { username: string; name: string; roles: Role[]; note?: string }[] = [
  { username: 'siti', name: 'Siti Rahayu', roles: ['policyholder'] },
  { username: 'budi', name: 'Budi Santoso', roles: ['policyholder'] },
  { username: 'dewi.k', name: 'Dewi Kartika', roles: ['policyholder'] },
  { username: 'officer', name: 'Andi Pratama', roles: ['officer'] },
  { username: 'officer2', name: 'Dewi Lestari', roles: ['officer'], note: 'Rp15 jt' },
  { username: 'supervisor', name: 'Rina Wijaya', roles: ['supervisor'] },
  { username: 'supervisor2', name: 'Hendra Gunawan', roles: ['supervisor'] },
  { username: 'committee', name: 'Komite Klaim', roles: ['committee'] },
  { username: 'siu', name: 'Agus Setiawan', roles: ['siu'] },
  { username: 'surveyor', name: 'Joko Susilo', roles: ['surveyor'] },
  { username: 'admin', name: 'Admin Klaim', roles: ['admin'] },
]

export function AuthLayout({ children }: { children: ReactNode }) {
  const { t } = useI18n()
  return (
    <div className="flex min-h-dvh flex-col bg-slate-100">
      <header className="flex items-center justify-between px-4 py-3">
        <span className="flex items-center gap-2 font-semibold text-slate-900">
          <span className="flex size-8 items-center justify-center rounded-lg bg-accent-700 text-white">
            <ShieldCheck className="size-5" aria-hidden="true" />
          </span>
          {t('app.name')}
        </span>
        <LanguageToggle />
      </header>
      <main id="main" className="flex flex-1 items-start justify-center px-4 pt-4 pb-12 sm:pt-10">
        {children}
      </main>
    </div>
  )
}

export function LoginPage() {
  const { t, lang, c } = useI18n()
  const { status, user, config, configError, sessionExpired, login, loginWithSso } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState<string | null>(null)
  useDocumentTitle(t('login.title'), t('app.name'))

  if (status === 'loading') return <FullPageSpinner />
  if (status === 'authenticated' && user) return <Navigate to={from || landingPath(user)} replace />

  const keycloak = config?.mode === 'keycloak'
  const showDemo = !!config && config.environment !== 'production' && !keycloak

  async function signIn(name: string, pass: string, key: string) {
    setPending(key)
    setError(null)
    try {
      const signedIn = await login(name, pass)
      navigate(from || landingPath(signedIn), { replace: true })
    } catch (e) {
      setError(isApiError(e) ? e.text(lang) : t('common.genericError'))
    } finally {
      setPending(null)
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void signIn(username.trim(), password, 'form')
  }

  return (
    <AuthLayout>
      <div className="w-full max-w-md space-y-4">
        <div className="card p-6">
          <h1 className="text-xl font-semibold text-slate-900">{t('login.title')}</h1>
          <p className="mt-1 text-sm text-slate-600">{t('login.subtitle')}</p>
          {sessionExpired ? <Callout tone="warn" className="mt-4">{t('session.expired')}</Callout> : null}
          {configError ? <Callout tone="fail" className="mt-4">{t('login.configError')}</Callout> : null}
          {keycloak ? (
            <div className="mt-5 space-y-3">
              <Button
                variant="primary"
                className="w-full"
                icon={<KeyRound className="size-4" aria-hidden="true" />}
                loading={pending === 'sso'}
                onClick={async () => {
                  setPending('sso')
                  try {
                    await loginWithSso(from || '/')
                  } catch (e) {
                    setError(e instanceof Error ? e.message : t('common.genericError'))
                    setPending(null)
                  }
                }}
              >
                {t('login.sso')}
              </Button>
              <p className="text-xs text-slate-500">{t('login.ssoHint')}</p>
              {error ? <Callout tone="fail" role="alert">{error}</Callout> : null}
            </div>
          ) : (
            <form className="mt-5 space-y-4" onSubmit={onSubmit} noValidate>
              <TextField label={t('login.username')} autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required autoCapitalize="none" spellCheck={false} />
              <TextField label={t('login.password')} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
              {error ? <Callout tone="fail" role="alert">{error}</Callout> : null}
              <Button type="submit" variant="primary" className="w-full" loading={pending === 'form'} disabled={!username || !password || !!pending} icon={<LogIn className="size-4" aria-hidden="true" />}>
                {pending === 'form' ? t('login.submitting') : t('login.submit')}
              </Button>
              <p className="text-center text-sm text-slate-600">
                {t('login.noAccount')}{' '}
                <Link to="/register" className="link">
                  {t('login.register')}
                </Link>
              </p>
            </form>
          )}
        </div>

        {showDemo ? (
          <section className="card p-4" aria-labelledby="demo-heading">
            <h2 id="demo-heading" className="text-sm font-semibold text-slate-900">
              {t('login.demoTitle')}
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">{t('login.demoHint', { env: config?.environment ?? '' })}</p>
            <ul className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {DEMO_ACCOUNTS.map((account) => (
                <li key={account.username}>
                  <button
                    type="button"
                    disabled={!!pending}
                    onClick={() => signIn(account.username, DEMO_PASSWORD, account.username)}
                    className="flex w-full items-center gap-2 rounded-md border border-slate-200 bg-white px-2.5 py-2 text-left hover:border-accent-300 hover:bg-accent-50 disabled:opacity-60"
                  >
                    <UserRound className="size-4 shrink-0 text-slate-500" aria-hidden="true" />
                    <span className="min-w-0 leading-tight">
                      <span className="block truncate text-sm font-medium text-slate-900">{account.username}</span>
                      <span className="block truncate text-[11px] text-slate-500">
                        {account.roles.map((r) => c('role', r)).join(', ')}
                        {account.note ? ` · ${account.note}` : ''}
                      </span>
                    </span>
                    {pending === account.username ? <span className="ml-auto text-xs text-slate-500">…</span> : null}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </div>
    </AuthLayout>
  )
}
