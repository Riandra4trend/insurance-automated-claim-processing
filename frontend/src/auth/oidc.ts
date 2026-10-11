import type { KeycloakConfig } from '../api/types'
import { readJson, removeStorage, writeJson } from '../lib/storage'
import type { Session } from './session'

/**
 * OpenID Connect Authorization Code flow with PKCE against Keycloak, without a client library.
 * Endpoints: {url}/realms/{realm}/protocol/openid-connect/{auth,token,logout}.
 */

const PENDING_KEY = 'ct.oidc.pending'

interface PendingLogin {
  state: string
  verifier: string
  nonce: string
  returnTo: string
  createdAt: number
}

interface TokenResponse {
  access_token: string
  refresh_token?: string
  id_token?: string
  expires_in?: number
  token_type?: string
}

export function oidcBase(kc: KeycloakConfig): string {
  return `${kc.url.replace(/\/+$/, '')}/realms/${encodeURIComponent(kc.realm)}/protocol/openid-connect`
}

export function redirectUri(): string {
  return `${window.location.origin}/auth/callback`
}

function base64Url(bytes: Uint8Array): string {
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function randomString(byteLength = 32): string {
  const bytes = new Uint8Array(byteLength)
  crypto.getRandomValues(bytes)
  return base64Url(bytes)
}

async function challengeFor(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))
  return base64Url(new Uint8Array(digest))
}

/** Redirects the browser to the Keycloak login page. */
export async function startOidcLogin(kc: KeycloakConfig, returnTo: string): Promise<void> {
  const pending: PendingLogin = { state: randomString(16), verifier: randomString(48), nonce: randomString(16), returnTo, createdAt: Date.now() }
  writeJson(PENDING_KEY, pending, 'session')
  const params = new URLSearchParams({
    client_id: kc.client_id,
    response_type: 'code',
    scope: 'openid profile email',
    redirect_uri: redirectUri(),
    state: pending.state,
    nonce: pending.nonce,
    code_challenge: await challengeFor(pending.verifier),
    code_challenge_method: 'S256',
  })
  window.location.assign(`${oidcBase(kc)}/auth?${params.toString()}`)
}

function toSession(tokens: TokenResponse, previous?: Session | null): Session {
  return {
    mode: 'keycloak',
    accessToken: tokens.access_token,
    refreshToken: tokens.refresh_token ?? previous?.refreshToken,
    idToken: tokens.id_token ?? previous?.idToken,
    expiresAt: tokens.expires_in ? Date.now() + tokens.expires_in * 1000 : undefined,
  }
}

async function tokenRequest(kc: KeycloakConfig, body: Record<string, string>): Promise<TokenResponse> {
  const response = await fetch(`${oidcBase(kc)}/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams(body).toString(),
  })
  if (!response.ok) {
    let reason = `HTTP ${response.status}`
    try {
      const data = (await response.json()) as { error_description?: string; error?: string }
      reason = data.error_description || data.error || reason
    } catch {
      /* keep the HTTP status */
    }
    throw new Error(reason)
  }
  return (await response.json()) as TokenResponse
}

/** Exchanges the authorization code from the callback URL; returns the session and where to go next. */
export async function completeOidcLogin(kc: KeycloakConfig, search: URLSearchParams): Promise<{ session: Session; returnTo: string }> {
  const error = search.get('error')
  if (error) throw new Error(search.get('error_description') || error)
  const code = search.get('code')
  const state = search.get('state')
  const pending = readJson<PendingLogin>(PENDING_KEY, 'session')
  removeStorage(PENDING_KEY, 'session')
  if (!code || !state || !pending || pending.state !== state) throw new Error('Invalid or expired sign-in state')
  const tokens = await tokenRequest(kc, {
    grant_type: 'authorization_code',
    client_id: kc.client_id,
    code,
    redirect_uri: redirectUri(),
    code_verifier: pending.verifier,
  })
  return { session: toSession(tokens), returnTo: pending.returnTo || '/' }
}

export async function refreshOidcSession(kc: KeycloakConfig, session: Session): Promise<Session> {
  if (!session.refreshToken) throw new Error('No refresh token')
  const tokens = await tokenRequest(kc, { grant_type: 'refresh_token', client_id: kc.client_id, refresh_token: session.refreshToken })
  return toSession(tokens, session)
}

export function oidcLogoutUrl(kc: KeycloakConfig, session: Session | null): string {
  const params = new URLSearchParams({ client_id: kc.client_id, post_logout_redirect_uri: `${window.location.origin}/login` })
  if (session?.idToken) params.set('id_token_hint', session.idToken)
  return `${oidcBase(kc)}/logout?${params.toString()}`
}
