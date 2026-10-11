import { LogOut, ShieldX } from 'lucide-react'
import type { ReactNode } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import type { Role } from '../api/types'
import { Button, ButtonLink } from '../components/Button'
import { EmptyState, Spinner } from '../components/Feedback'
import { PageContainer } from '../components/Layout'
import { useI18n } from '../i18n'
import { useAuth } from './AuthContext'
import { landingPath } from './roles'

export function FullPageSpinner() {
  const { t } = useI18n()
  return (
    <div className="flex min-h-dvh items-center justify-center">
      <Spinner label={t('common.loading')} />
    </div>
  )
}

/** Signed-in area: waits for the session check, otherwise redirects to /login (remembering the target). */
export function RequireAuth({ children }: { children?: ReactNode }) {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'loading') return <FullPageSpinner />
  if (status === 'anonymous') return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return children ? <>{children}</> : <Outlet />
}

/** Role gate for a route subtree; the user needs at least one of the roles. */
export function RequireRole({ roles, children }: { roles: Role[]; children?: ReactNode }) {
  const { user } = useAuth()
  const { t } = useI18n()
  if (!user || !roles.some((r) => user.roles.includes(r))) {
    return (
      <PageContainer width="narrow">
        <EmptyState icon={<ShieldX />} title={t('forbidden.title')} action={<ButtonLink to={landingPath(user)}>{t('notFound.home')}</ButtonLink>}>
          {t('forbidden.body')}
        </EmptyState>
      </PageContainer>
    )
  }
  return children ? <>{children}</> : <Outlet />
}

/** Signed-in user without any known role: explain and offer to sign out. */
export function NoAccessPage() {
  const { t } = useI18n()
  const { logout } = useAuth()
  return (
    <PageContainer width="narrow">
      <EmptyState
        icon={<ShieldX />}
        title={t('forbidden.title')}
        action={
          <Button onClick={logout} icon={<LogOut className="size-4" aria-hidden="true" />}>
            {t('header.signOut')}
          </Button>
        }
      >
        {t('forbidden.body')}
      </EmptyState>
    </PageContainer>
  )
}

/** "/" -> the landing page of the signed-in user's roles. */
export function HomeRedirect() {
  const { user, status } = useAuth()
  if (status === 'loading') return <FullPageSpinner />
  return <Navigate to={landingPath(user)} replace />
}
