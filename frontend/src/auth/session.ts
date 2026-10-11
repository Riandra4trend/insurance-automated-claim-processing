import { readJson, removeStorage, writeJson } from '../lib/storage'

/** The signed-in session: a local JWT or Keycloak tokens. Kept in localStorage (guarded) so reloads stay signed in. */
export interface Session {
  mode: 'local' | 'keycloak'
  accessToken: string
  refreshToken?: string
  idToken?: string
  /** Epoch milliseconds when the access token expires (Keycloak only). */
  expiresAt?: number
}

const KEY = 'ct.session'
let current: Session | null = readJson<Session>(KEY)

export const sessionStore = {
  get(): Session | null {
    return current
  },
  token(): string | null {
    return current?.accessToken ?? null
  },
  set(session: Session): void {
    current = session
    writeJson(KEY, session)
  },
  clear(): void {
    current = null
    removeStorage(KEY)
  },
}
