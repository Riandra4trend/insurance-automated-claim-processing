import type { Bi } from './types'
import type { Lang } from '../i18n'

/**
 * fetch wrapper for /api/v1: bearer token, JSON bodies, multipart uploads and error normalisation.
 *
 * Error bodies come in three shapes and all become an ApiError with a code and a bilingual message:
 *  - domain errors     {"error": {"code", "message": {"id","en"}, "details"}}
 *  - validation errors {"error": {"code": "VALIDATION_ERROR", ..., "details": {"errors": [...]}}}
 *  - framework errors  {"detail": "..."} (English only; known texts are translated below)
 */

export const API_BASE = '/api/v1'

export interface ValidationIssue {
  loc: (string | number)[]
  msg: string
  type?: string
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly bilingual: Bi
  readonly details: Record<string, unknown> | null

  constructor(status: number, code: string, message: Bi, details: Record<string, unknown> | null = null) {
    super(message.en)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.bilingual = message
    this.details = details
  }

  /** Message in the UI language, plus the first validation issue when there is one. */
  text(lang: Lang): string {
    const base = this.bilingual[lang] || this.bilingual.en
    const issue = this.validationIssues[0]
    if (this.code === 'VALIDATION_ERROR' && issue) {
      const field = issue.loc.filter((p) => p !== 'body').join('.')
      return `${base}: ${field ? field + ' — ' : ''}${issue.msg}`
    }
    return base
  }

  get validationIssues(): ValidationIssue[] {
    const errors = this.details?.errors
    if (!Array.isArray(errors)) return []
    return errors.filter((e): e is ValidationIssue => typeof e === 'object' && e !== null && 'msg' in e)
  }

  /** Plain string list in details.errors (e.g. config publish failures). */
  get errorList(): string[] {
    const errors = this.details?.errors
    if (!Array.isArray(errors)) return []
    return errors.map((e) => (typeof e === 'string' ? e : typeof e === 'object' && e && 'msg' in e ? String((e as ValidationIssue).msg) : JSON.stringify(e)))
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

/** Indonesian texts for the framework (HTTPException) messages the backend raises. */
const DETAIL_ID: Record<string, string> = {
  'Invalid username or password': 'Nama pengguna atau kata sandi salah',
  'insufficient role': 'Anda tidak memiliki akses untuk tindakan ini',
  'missing bearer token': 'Sesi tidak ditemukan; silakan masuk kembali',
  'token expired': 'Sesi telah berakhir; silakan masuk kembali',
  'invalid token': 'Sesi tidak valid; silakan masuk kembali',
  'unknown or disabled account': 'Akun tidak dikenal atau dinonaktifkan',
  'account disabled': 'Akun dinonaktifkan',
  'Invalid NIK': 'NIK tidak valid',
  'Policy number and NIK do not match our records': 'Nomor polis dan NIK tidak sesuai dengan data kami',
  'Username already taken': 'Nama pengguna sudah dipakai',
  'username exists': 'Nama pengguna sudah ada',
  'Use the Keycloak login (AUTH_MODE=keycloak)': 'Gunakan login SSO (Keycloak)',
  'Registration is handled by Keycloak': 'Pendaftaran dilakukan melalui SSO (Keycloak)',
  'page not found': 'Halaman tidak ditemukan',
  'field not found': 'Data tidak ditemukan',
  'finding not found': 'Temuan tidak ditemukan',
  'flag not found': 'Flag tidak ditemukan',
  'case not found': 'Kasus tidak ditemukan',
  'version not found': 'Versi tidak ditemukan',
  'user not found': 'Pengguna tidak ditemukan',
  'unknown queue': 'Antrean tidak dikenal',
  'unknown config kind': 'Jenis konfigurasi tidak dikenal',
  'not found': 'Tidak ditemukan',
  'too many files in one request': 'Terlalu banyak berkas dalam satu unggahan',
  'SIU may only edit fraud rule tables': 'SIU hanya dapat mengubah tabel aturan fraud',
  'SIU may only publish fraud rule tables': 'SIU hanya dapat menerbitkan tabel aturan fraud',
  'invalid or expired link': 'Tautan tidak valid atau sudah kedaluwarsa',
}

const STATUS_TEXT: Record<number, Bi> = {
  400: { id: 'Permintaan tidak dapat diproses', en: 'The request could not be processed' },
  401: { id: 'Silakan masuk kembali', en: 'Please sign in again' },
  403: { id: 'Anda tidak memiliki akses untuk tindakan ini', en: 'You do not have access to this action' },
  404: { id: 'Data tidak ditemukan', en: 'Not found' },
  409: { id: 'Terjadi konflik dengan data terbaru', en: 'Conflict with the current state' },
  413: { id: 'Berkas terlalu besar', en: 'The file is too large' },
  415: { id: 'Jenis berkas tidak didukung', en: 'Unsupported file type' },
  422: { id: 'Data tidak valid', en: 'Invalid data' },
  500: { id: 'Terjadi kesalahan pada server', en: 'Server error' },
  502: { id: 'Server tidak tersedia', en: 'The server is unavailable' },
  503: { id: 'Layanan sedang tidak tersedia', en: 'The service is temporarily unavailable' },
}

function statusText(status: number): Bi {
  return STATUS_TEXT[status] ?? (status >= 500 ? STATUS_TEXT[500] : STATUS_TEXT[400])
}

function isBi(value: unknown): value is Bi {
  return typeof value === 'object' && value !== null && typeof (value as Bi).en === 'string'
}

export function normalizeError(status: number, body: unknown): ApiError {
  if (typeof body === 'object' && body !== null) {
    const record = body as Record<string, unknown>
    const err = record.error
    if (typeof err === 'object' && err !== null) {
      const e = err as Record<string, unknown>
      const message = isBi(e.message)
        ? { id: e.message.id || e.message.en, en: e.message.en }
        : typeof e.message === 'string'
          ? { id: e.message, en: e.message }
          : statusText(status)
      const details = typeof e.details === 'object' && e.details !== null ? (e.details as Record<string, unknown>) : null
      return new ApiError(status, typeof e.code === 'string' ? e.code : `HTTP_${status}`, message, details)
    }
    const detail = record.detail
    if (typeof detail === 'string') {
      return new ApiError(status, `HTTP_${status}`, { id: DETAIL_ID[detail] ?? detail, en: detail })
    }
    if (Array.isArray(detail)) {
      const base = STATUS_TEXT[422]
      return new ApiError(status, 'VALIDATION_ERROR', base, { errors: detail })
    }
    if (typeof detail === 'object' && detail !== null) {
      return new ApiError(status, `HTTP_${status}`, statusText(status), detail as Record<string, unknown>)
    }
  }
  return new ApiError(status, `HTTP_${status}`, statusText(status))
}

// ------------------------------------------------------------------------------------------ configuration

type TokenGetter = () => string | null
let getToken: TokenGetter = () => null
let onUnauthorized: (() => void) | null = null

export function configureApiClient(options: { getToken: TokenGetter; onUnauthorized: () => void }): void {
  getToken = options.getToken
  onUnauthorized = options.onUnauthorized
}

export type QueryValue = string | number | boolean | null | undefined
export type QueryParams = Record<string, QueryValue>

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  form?: FormData
  query?: QueryParams
  signal?: AbortSignal
  /** The login call itself returns 401 for bad credentials; do not treat that as an expired session. */
  skipAuthRedirect?: boolean
  /** Send without the Authorization header (public endpoints). */
  anonymous?: boolean
}

export function buildUrl(path: string, query?: QueryParams): string {
  const url = path.startsWith('/api/') ? path : `${API_BASE}${path}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    params.set(key, String(value))
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

async function send(path: string, options: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = options.anonymous ? null : getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let body: BodyInit | undefined
  if (options.form) {
    body = options.form
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }
  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? (body ? 'POST' : 'GET'),
      headers,
      body,
      signal: options.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'NETWORK_ERROR', { id: 'Tidak dapat terhubung ke server', en: 'Cannot reach the server' })
  }
  if (!response.ok) {
    let parsed: unknown = null
    try {
      parsed = await response.json()
    } catch {
      parsed = null
    }
    const error = normalizeError(response.status, parsed)
    if (response.status === 401 && !options.skipAuthRedirect && token) onUnauthorized?.()
    throw error
  }
  return response
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await send(path, options)
  if (response.status === 204) return undefined as T
  const text = await response.text()
  if (!text) return undefined as T
  try {
    return JSON.parse(text) as T
  } catch {
    return text as T
  }
}

/** Authenticated file download (e.g. the training-data export) -> Blob + filename from Content-Disposition. */
export async function apiBlob(path: string, options: RequestOptions = {}): Promise<{ blob: Blob; filename: string | null }> {
  const response = await send(path, { ...options, method: options.method ?? 'GET' })
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition)
  return { blob: await response.blob(), filename: match ? decodeURIComponent(match[1]) : null }
}

export const api = {
  get: <T>(path: string, query?: QueryParams, options: Omit<RequestOptions, 'query' | 'method'> = {}) =>
    apiRequest<T>(path, { ...options, query, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options: Omit<RequestOptions, 'body' | 'method'> = {}) =>
    apiRequest<T>(path, { ...options, body: body ?? {}, method: 'POST' }),
  patch: <T>(path: string, body: unknown) => apiRequest<T>(path, { body, method: 'PATCH' }),
  put: <T>(path: string, body: unknown) => apiRequest<T>(path, { body, method: 'PUT' }),
  del: <T = void>(path: string) => apiRequest<T>(path, { method: 'DELETE' }),
  upload: <T>(path: string, form: FormData) => apiRequest<T>(path, { form, method: 'POST' }),
}
