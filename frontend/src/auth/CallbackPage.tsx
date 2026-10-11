import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Callout, Spinner } from '../components/Feedback'
import { useI18n } from '../i18n'
import { useAuth } from './AuthContext'
import { AuthLayout } from './LoginPage'

/** /auth/callback: finishes the OIDC Authorization Code + PKCE flow and continues to the original page. */
export function CallbackPage() {
  const { t } = useI18n()
  const { completeSso } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return // the authorization code can only be redeemed once (StrictMode runs effects twice)
    started.current = true
    const search = new URLSearchParams(window.location.search)
    completeSso(search)
      .then((returnTo) => navigate(returnTo || '/', { replace: true }))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
  }, [completeSso, navigate])

  return (
    <AuthLayout>
      <div className="card w-full max-w-md p-6">
        {error ? (
          <div className="space-y-4">
            <Callout tone="fail" role="alert" title={t('callback.error')}>
              {error}
            </Callout>
            <Link to="/login" className="link text-sm">
              {t('callback.again')}
            </Link>
          </div>
        ) : (
          <Spinner label={t('callback.title')} />
        )}
      </div>
    </AuthLayout>
  )
}
