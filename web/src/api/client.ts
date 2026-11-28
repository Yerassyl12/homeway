/**
 * Клиент API. Access-токен хранится только в памяти; refresh — в httpOnly cookie,
 * которую JavaScript не видит. При 401 делаем один refresh и повторяем запрос.
 */

export const API_BASE = '/api/v1'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

export interface UserOut {
  id: string
  phone: string
  full_name: string
  role: 'company_admin' | 'venue_admin' | 'driver'
  is_active: boolean
  must_change_password: boolean
  created_at: string
  last_login_at: string | null
}

export interface TokenOut {
  access_token: string
  expires_in: number
  must_change_password: boolean
  user: UserOut
}

let accessToken: string | null = null
let refreshInFlight: Promise<TokenOut | null> | null = null
let onSessionLost: (() => void) | null = null

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function setOnSessionLost(handler: (() => void) | null): void {
  onSessionLost = handler
}

async function parseError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as {
      error?: { code: string; message: string; details?: unknown }
    }
    if (body.error) {
      return new ApiError(response.status, body.error.code, body.error.message, body.error.details)
    }
  } catch {
    // не JSON
  }
  return new ApiError(response.status, 'http_error', `Ошибка ${response.status}`)
}

/** Обновить сессию по cookie. Параллельные вызовы ждут один и тот же запрос. */
export function refreshSession(): Promise<TokenOut | null> {
  refreshInFlight ??= (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        credentials: 'same-origin',
      })
      if (!response.ok) {
        accessToken = null
        return null
      }
      const tokens = (await response.json()) as TokenOut
      accessToken = tokens.access_token
      return tokens
    } finally {
      refreshInFlight = null
    }
  })()
  return refreshInFlight
}

interface RequestOptions {
  method?: string
  /** JSON-тело; FormData отправляется как multipart (для загрузки фото). */
  body?: unknown
  retry?: boolean
}

/** Запрос с токеном; при 401 — один refresh и повтор. Возвращает сырой ответ (ok). */
async function request(path: string, options: RequestOptions): Promise<Response> {
  const { method = 'GET', body, retry = true } = options
  const headers: Record<string, string> = {}
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      credentials: 'same-origin',
    })
  } catch {
    throw new ApiError(0, 'network_error', 'Нет связи с сервером')
  }

  if (response.status === 401 && retry && !path.startsWith('/auth/')) {
    const refreshed = await refreshSession()
    if (refreshed) return request(path, { method, body, retry: false })
    onSessionLost?.()
  }
  if (!response.ok) throw await parseError(response)
  return response
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await request(path, options)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

/** Файл, доступный только с токеном (например, фото машины). */
export async function apiBlob(path: string): Promise<Blob> {
  return (await request(path, {})).blob()
}
