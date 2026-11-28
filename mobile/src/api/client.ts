/**
 * Клиент API для мобильного приложения.
 * Access-токен — в памяти, refresh-токен — в зашифрованном хранилище устройства
 * (expo-secure-store: Keychain на iOS, Keystore на Android).
 */
import { tokenStorage } from './tokenStorage'

export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')
const BASE = `${API_URL}/api/v1`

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
  refresh_token: string | null
  must_change_password: boolean
  user: UserOut
}

let accessToken: string | null = null
let refreshInFlight: Promise<TokenOut | null> | null = null
let onSessionLost: (() => void) | null = null

export function setOnSessionLost(handler: (() => void) | null): void {
  onSessionLost = handler
}

/** Заголовок авторизации для того, что грузится не через api() (например, <Image>). */
export function authHeaders(): Record<string, string> {
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {}
}

export async function saveTokens(tokens: TokenOut): Promise<void> {
  accessToken = tokens.access_token
  if (tokens.refresh_token) await tokenStorage.set(tokens.refresh_token)
}

export async function clearTokens(): Promise<void> {
  accessToken = null
  await tokenStorage.clear()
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

/** Обновить сессию по сохранённому refresh-токену. Параллельные вызовы ждут один запрос. */
export function refreshSession(): Promise<TokenOut | null> {
  refreshInFlight ??= (async () => {
    try {
      const refreshToken = await tokenStorage.get()
      if (!refreshToken) return null
      let response: Response
      try {
        response = await fetch(`${BASE}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh_token: refreshToken }),
        })
      } catch {
        // Нет сети — не разлогиниваем, токен ещё может быть действителен.
        throw new ApiError(0, 'network_error', 'Нет связи с сервером')
      }
      if (!response.ok) {
        await clearTokens()
        return null
      }
      const tokens = (await response.json()) as TokenOut
      await saveTokens(tokens)
      return tokens
    } finally {
      refreshInFlight = null
    }
  })()
  return refreshInFlight
}

export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown; retry?: boolean } = {},
): Promise<T> {
  const { method = 'GET', body, retry = true } = options
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`

  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'network_error', 'Нет связи с сервером')
  }

  if (response.status === 401 && retry && !path.startsWith('/auth/')) {
    const refreshed = await refreshSession()
    if (refreshed) return api<T>(path, { method, body, retry: false })
    onSessionLost?.()
  }
  if (!response.ok) throw await parseError(response)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}
