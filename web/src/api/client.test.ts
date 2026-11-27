import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, refreshSession, setAccessToken, setOnSessionLost } from './client'

function json(status: number, body: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const tokens = (access: string) => ({
  access_token: access,
  expires_in: 900,
  must_change_password: false,
  user: { id: '1' },
})

describe('api client', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    setAccessToken('old-access')
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    setOnSessionLost(null)
  })

  it('sends the access token', async () => {
    fetchMock.mockResolvedValueOnce(json(200, { ok: true }))

    await api('/me')

    const [, init] = fetchMock.mock.calls[0]
    expect(init.headers.Authorization).toBe('Bearer old-access')
  })

  it('refreshes once on 401 and retries with the new token', async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: 'x' } }))
      .mockResolvedValueOnce(json(200, tokens('new-access')))
      .mockResolvedValueOnce(json(200, { items: [] }))

    const result = await api<{ items: unknown[] }>('/users')

    expect(result).toEqual({ items: [] })
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/auth/refresh')
    expect(fetchMock.mock.calls[2][1].headers.Authorization).toBe('Bearer new-access')
  })

  it('reports lost session when refresh fails', async () => {
    const lost = vi.fn()
    setOnSessionLost(lost)
    fetchMock
      .mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: 'Требуется вход' } }))
      .mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: 'x' } }))

    await expect(api('/users')).rejects.toMatchObject({ status: 401, code: 'unauthorized' })
    expect(lost).toHaveBeenCalledOnce()
  })

  it('does not try to refresh for auth endpoints', async () => {
    fetchMock.mockResolvedValueOnce(
      json(401, { error: { code: 'invalid_credentials', message: 'Неверный телефон или пароль' } }),
    )

    const error = (await api('/auth/login', { method: 'POST', body: {} }).catch(
      (e: unknown) => e,
    )) as ApiError

    expect(error).toBeInstanceOf(ApiError)
    expect(error.message).toBe('Неверный телефон или пароль')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('shares one refresh request between parallel callers', async () => {
    fetchMock.mockResolvedValue(json(200, tokens('shared')))

    const [a, b] = await Promise.all([refreshSession(), refreshSession()])

    expect(a?.access_token).toBe('shared')
    expect(b?.access_token).toBe('shared')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('maps network failure to a readable error', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))

    await expect(api('/me')).rejects.toMatchObject({ code: 'network_error' })
  })
})
