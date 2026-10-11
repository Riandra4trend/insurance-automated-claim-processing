import { LogOut, Menu, ShieldCheck, X } from 'lucide-react'
import { Suspense, useEffect, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { landingPath, navFor } from '../auth/roles'
import { LANGS, useI18n } from '../i18n'
import { initials } from '../lib/format'
import { useDocumentTitle } from '../lib/hooks'

export function LanguageToggle({ className = '' }: { className?: string }) {
  const { lang, setLang, t } = useI18n()
  return (
    <div role="group" aria-label={t('header.language')} className={`inline-flex overflow-hidden rounded-md border border-slate-300 bg-white ${className}`}>
      {LANGS.map((code) => (
        <button
          key={code}
          type="button"
          lang={code}
          aria-pressed={lang === code}
          title={t(code === 'id' ? 'lang.id' : 'lang.en')}
          onClick={() => setLang(code)}
          className={`px-2.5 py-1 text-xs font-semibold uppercase ${lang === code ? 'bg-slate-800 text-white' : 'text-slate-700 hover:bg-slate-100'}`}
        >
          {code}
        </button>
      ))}
    </div>
  )
}

function Brand({ to }: { to: string }) {
  const { t } = useI18n()
  return (
    <NavLink to={to} className="flex items-center gap-2 rounded-md text-slate-900">
      <span className="flex size-8 items-center justify-center rounded-lg bg-accent-700 text-white">
        <ShieldCheck className="size-5" aria-hidden="true" />
      </span>
      <span className="leading-tight">
        <span className="block text-sm font-semibold">{t('app.name')}</span>
        <span className="block text-[11px] text-slate-500">{t('app.tagline')}</span>
      </span>
    </NavLink>
  )
}

/** Authenticated layout: header with role-based navigation (union of the user's roles), language and sign-out. */
export function AppShell() {
  const { user, logout } = useAuth()
  const { t, c } = useI18n()
  const location = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  const items = navFor(user)

  useEffect(() => setMenuOpen(false), [location.pathname])

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `inline-flex items-center gap-1.5 rounded-md px-2.5 py-2 text-sm font-medium whitespace-nowrap ${isActive ? 'bg-accent-50 text-accent-800' : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'}`

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only z-50 rounded bg-white px-3 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        {t('nav.skip')}
      </a>
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-4 px-4">
          <Brand to={landingPath(user)} />
          <nav aria-label={t('nav.main')} className="hidden min-w-0 flex-1 lg:block">
            <ul className="relative flex items-center gap-1 overflow-x-auto">
              {items.map((item) => (
                <li key={item.to}>
                  <NavLink to={item.to} end={item.to === '/my/claims'} className={navLinkClass}>
                    <item.icon className="size-4" aria-hidden="true" />
                    {t(item.label)}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <LanguageToggle />
            {user ? (
              <div className="hidden items-center gap-2 sm:flex">
                <span className="flex size-8 items-center justify-center rounded-full bg-slate-200 text-xs font-semibold text-slate-700" aria-hidden="true">
                  {initials(user.full_name)}
                </span>
                <span className="leading-tight">
                  <span className="block max-w-40 truncate text-sm font-medium text-slate-900">{user.full_name}</span>
                  <span className="block max-w-40 truncate text-[11px] text-slate-500">{user.roles.map((r) => c('role', r)).join(', ')}</span>
                </span>
              </div>
            ) : null}
            <button type="button" onClick={logout} className="hidden items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-slate-700 hover:bg-slate-100 sm:inline-flex">
              <LogOut className="size-4" aria-hidden="true" />
              {t('header.signOut')}
            </button>
            <button
              type="button"
              className="inline-flex items-center rounded-md p-2 text-slate-700 hover:bg-slate-100 lg:hidden"
              aria-expanded={menuOpen}
              aria-controls="mobile-nav"
              onClick={() => setMenuOpen((open) => !open)}
            >
              {menuOpen ? <X className="size-5" aria-hidden="true" /> : <Menu className="size-5" aria-hidden="true" />}
              <span className="sr-only">{t('nav.menu')}</span>
            </button>
          </div>
        </div>
        {menuOpen ? (
          <nav id="mobile-nav" aria-label={t('nav.main')} className="border-t border-slate-200 bg-white px-4 py-3 lg:hidden">
            <ul className="space-y-1">
              {items.map((item) => (
                <li key={item.to}>
                  <NavLink to={item.to} end={item.to === '/my/claims'} className={({ isActive }) => `${navLinkClass({ isActive })} w-full`}>
                    <item.icon className="size-4" aria-hidden="true" />
                    {t(item.label)}
                  </NavLink>
                </li>
              ))}
            </ul>
            {user ? (
              <div className="mt-3 flex items-center justify-between border-t border-slate-200 pt-3">
                <span className="text-sm text-slate-700">{user.full_name}</span>
                <button type="button" onClick={logout} className="inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100">
                  <LogOut className="size-4" aria-hidden="true" />
                  {t('header.signOut')}
                </button>
              </div>
            ) : null}
          </nav>
        ) : null}
      </header>
      <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
        <Suspense fallback={<RouteFallback />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}

/** Shown while a lazily loaded page chunk downloads. */
export function RouteFallback() {
  const { t } = useI18n()
  return (
    <div className="flex justify-center px-4 py-16" role="status">
      <span className="text-sm text-slate-500">{t('common.loading')}</span>
    </div>
  )
}

/** Page width presets: narrow for the mobile-first portal, wide for staff tables, full for the workbench. */
export function PageContainer({ children, width = 'wide', className = '' }: { children: ReactNode; width?: 'narrow' | 'wide' | 'full'; className?: string }) {
  const max = width === 'narrow' ? 'max-w-3xl' : width === 'wide' ? 'max-w-7xl' : 'max-w-[1600px]'
  return <div className={`mx-auto w-full ${max} px-4 py-5 sm:py-6 ${className}`}>{children}</div>
}

export function PageHeader({ title, subtitle, actions, back }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; back?: ReactNode }) {
  const { t } = useI18n()
  useDocumentTitle(typeof title === 'string' ? title : null, t('app.name'))
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        {back ? <div className="mb-1">{back}</div> : null}
        <h1 className="text-xl font-semibold text-slate-900 sm:text-2xl">{title}</h1>
        {subtitle ? <p className="mt-1 max-w-3xl text-sm text-slate-600">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  )
}
