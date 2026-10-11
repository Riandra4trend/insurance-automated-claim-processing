import { Database, FileCheck2, ListChecks, ScrollText, Settings2, Tags, Users, Webhook } from 'lucide-react'
import { Suspense } from 'react'
import { Navigate, NavLink, Outlet } from 'react-router-dom'
import type { Role } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { PageContainer, RouteFallback } from '../../components/Layout'
import { useI18n, type MessageKey } from '../../i18n'

const ITEMS: { to: string; label: MessageKey; icon: typeof ListChecks; roles: Role[] }[] = [
  { to: '/admin/rules', label: 'admin.nav.rules', icon: ListChecks, roles: ['admin', 'siu'] },
  { to: '/admin/checklists', label: 'admin.nav.checklists', icon: FileCheck2, roles: ['admin'] },
  { to: '/admin/settings', label: 'admin.nav.settings', icon: Settings2, roles: ['admin'] },
  { to: '/admin/users', label: 'admin.nav.users', icon: Users, roles: ['admin'] },
  { to: '/admin/pricing', label: 'admin.nav.pricing', icon: Tags, roles: ['admin'] },
  { to: '/admin/webhooks', label: 'admin.nav.webhooks', icon: Webhook, roles: ['admin'] },
  { to: '/admin/data', label: 'admin.nav.data', icon: Database, roles: ['admin'] },
  { to: '/admin/audit', label: 'admin.nav.audit', icon: ScrollText, roles: ['admin', 'supervisor'] },
]

/** Administration area with a sub-menu filtered by role (SIU: fraud rule tables, supervisors: audit log). */
export function AdminLayout() {
  const { t } = useI18n()
  const { user } = useAuth()
  const items = ITEMS.filter((item) => user?.roles.some((r) => item.roles.includes(r)))
  return (
    <PageContainer>
      {items.length > 1 ? (
        <nav aria-label={t('admin.nav')} className="relative mb-5 overflow-x-auto border-b border-slate-200">
          <ul className="flex gap-1">
            {items.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  className={({ isActive }) =>
                    `-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-sm font-medium whitespace-nowrap ${
                      isActive ? 'border-accent-700 text-accent-800' : 'border-transparent text-slate-600 hover:border-slate-300 hover:text-slate-900'
                    }`
                  }
                >
                  <item.icon className="size-4" aria-hidden="true" />
                  {t(item.label)}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      ) : null}
      <Suspense fallback={<RouteFallback />}>
        <Outlet />
      </Suspense>
    </PageContainer>
  )
}

/** /admin -> first section the user may open. */
export function AdminIndex() {
  const { user } = useAuth()
  const first = ITEMS.find((item) => user?.roles.some((r) => item.roles.includes(r)))
  return <Navigate to={first?.to ?? '/'} replace />
}
