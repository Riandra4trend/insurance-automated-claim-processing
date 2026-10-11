import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, configureApiClient, isApiError, type ApiError } from '../api/client'
import type { AuthConfig, LoginResponse, Role, User } from '../api/types'
import { completeOidcLogin, oidcLogoutUrl, refreshOidcSession, startOidcLogin } from './oidc'
import { sessionStore } from './session'

type Status = 'loading' | 'authenticated' | 'anonymous'

interface AuthContextValue {
  status: Status
  user: User | null
  config: AuthConfig | null
  configError: ApiError | null
  /** True after a 401 ended the session (shown once on the login page). */
  sessionExpired: boolean
  login: (username: string, password: string) => Promise<User>
  acceptLogin: (response: LoginResponse) => void
  loginWithSso: (returnTo: string) => Promise<void>
  completeSso: (search: URLSearchParams) => Promise<string>
  logout: () => void
  hasRole: (...roles: Role[]) => boolean
}

const AuthContext = createContext<AuthContextValue | null>(null)

// The API client reads the bearer token from the session store; a 401 ends the session (RequireAuth then
// redirects to /login). Configured at module load so it is ready before any component effect runs.
let unauthorizedListener: (() => void) | null = null
configureApiClient({ getToken: () => sessionStore.token(), onUnauthorized: () => unauthorizedListener?.() })

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<Status>('loading')
  const [user, setUser] = useState<User | null>(null)
  const [config, setConfig] = useState<AuthConfig | null>(null)
  const [configError, setConfigError] = useState<ApiError | null>(null)
  const [sessionExpired, setSessionExpired] = useState(false)
  const [sessionVersion, setSessionVersion] = useState(0)
  const configRef = useRef<AuthConfig | null>(null)

  const endSession = useCallback(
    (expired: boolean) => {
      sessionStore.clear()
      setUser(null)
      setStatus('anonymous')
      setSessionExpired(expired)
      queryClient.clear()
    },
    [queryClient],
  )

  useEffect(() => {
    unauthorizedListener = () => endSession(true)
    return () => {
      unauthorizedListener = null
    }
  }, [endSession])

  // Bootstrap: auth configuration, then the current user when a session exists.
  useEffect(() => {
    let cancelled = false
    async function bootstrap() {
      try {
        const cfg = await api.get<AuthConfig>('/auth/config', undefined, { anonymous: true })
        if (cancelled) return
        configRef.current = cfg
        setConfig(cfg)
      } catch (error) {
        if (!cancelled && isApiError(error)) setConfigError(error)
      }
      if (!sessionStore.get()) {
        if (!cancelled) setStatus('anonymous')
        return
      }
      try {
        const me = await api.get<User>('/auth/me', undefined, { skipAuthRedirect: true })
        if (cancelled) return
        setUser(me)
        setStatus('authenticated')
      } catch (error) {
        if (cancelled) return
        sessionStore.clear()
        // A stored session the server no longer accepts (expired / revoked token) is reported on the login page.
        if (isApiError(error) && error.status === 401) setSessionExpired(true)
        setStatus('anonymous')
      }
    }
    void bootstrap()
    return () => {
      cancelled = true
    }
  }, [])

  // Keycloak: refresh the access token a minute before it expires.
  useEffect(() => {
    const session = sessionStore.get()
    const kc = config?.keycloak
    if (status !== 'authenticated' || !session || session.mode !== 'keycloak' || !session.expiresAt || !kc) return
    const delay = Math.max(5_000, session.expiresAt - Date.now() - 60_000)
    const timer = window.setTimeout(async () => {
      try {
        sessionStore.set(await refreshOidcSession(kc, session))
        setSessionVersion((v) => v + 1) // re-arms this effect for the next refresh
      } catch {
        endSession(true)
      }
    }, delay)
    return () => window.clearTimeout(timer)
  }, [status, config, sessionVersion, endSession])

  const acceptLogin = useCallback((response: LoginResponse) => {
    sessionStore.set({ mode: 'local', accessToken: response.access_token })
    setUser(response.user)
    setSessionExpired(false)
    setStatus('authenticated')
  }, [])

  const login = useCallback(
    async (username: string, password: string) => {
      const response = await api.post<LoginResponse>('/auth/login', { username, password }, { skipAuthRedirect: true, anonymous: true })
      queryClient.clear()
      acceptLogin(response)
      return response.user
    },
    [acceptLogin, queryClient],
  )

  const loginWithSso = useCallback(async (returnTo: string) => {
    const kc = configRef.current?.keycloak
    if (!kc) throw new Error('Keycloak is not configured')
    await startOidcLogin(kc, returnTo)
  }, [])

  const completeSso = useCallback(
    async (search: URLSearchParams) => {
      let kc = configRef.current?.keycloak
      if (!kc) {
        const cfg = await api.get<AuthConfig>('/auth/config', undefined, { anonymous: true })
        configRef.current = cfg
        setConfig(cfg)
        kc = cfg.keycloak ?? undefined
      }
      if (!kc) throw new Error('Keycloak is not configured')
      const { session, returnTo } = await completeOidcLogin(kc, search)
      sessionStore.set(session)
      const me = await api.get<User>('/auth/me', undefined, { skipAuthRedirect: true })
      queryClient.clear()
      setUser(me)
      setSessionExpired(false)
      setStatus('authenticated')
      return returnTo
    },
    [queryClient],
  )

  const logout = useCallback(() => {
    const session = sessionStore.get()
    const kc = configRef.current?.keycloak
    endSession(false)
    if (session?.mode === 'keycloak' && kc) window.location.assign(oidcLogoutUrl(kc, session))
  }, [endSession])

  const hasRole = useCallback((...roles: Role[]) => !!user && roles.some((r) => user.roles.includes(r)), [user])

  const value = useMemo<AuthContextValue>(
    () => ({ status, user, config, configError, sessionExpired, login, acceptLogin, loginWithSso, completeSso, logout, hasRole }),
    [status, user, config, configError, sessionExpired, login, acceptLogin, loginWithSso, completeSso, logout, hasRole],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}

/** The signed-in user (only use below RequireAuth). */
export function useUser(): User {
  const { user } = useAuth()
  if (!user) throw new Error('useUser requires an authenticated user')
  return user
}
