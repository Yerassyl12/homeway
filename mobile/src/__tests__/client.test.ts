import { api, clearTokens, refreshSession, saveTokens, setOnSessionLost } from '../api/client'

const store: { value: string | null } = { value: null }

jest.mock('../api/tokenStorage', () => ({
  tokenStorage: {
    get: jest.fn(async () => store.value),
    set: jest.fn(async (v: string) => {
      store.value = v
    }),
    clear: jest.fn(async () => {
      store.value = null
    }),
  },
}))

function json(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response
}

const tokens = (access: string, refresh: string) => ({
  access_token: access,
  refresh_token: refresh,
  expires_in: 900,
  must_change_password: false,
  user: { id: 'u1', role: 'driver' },
})

describe('mobile api client', () => {
  const fetchMock = jest.fn()

  beforeEach(async () => {
    fetchMock.mockReset()
    globalThis.fetch = fetchMock as unknown as typeof fetch
    await clearTokens()
    setOnSessionLost(null)
  })

  it('keeps the refresh token in secure storage', async () => {
    await saveTokens(tokens('a1', 'r1') as never)

    expect(store.value).toBe('r1')
  })

  it('restores the session from the stored refresh token (no password)', async () => {
    store.value = 'r1'
    fetchMock.mockResolvedValueOnce(json(200, tokens('a2', 'r2')))

    const result = await refreshSession()

    expect(result?.access_token).toBe('a2')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ refresh_token: 'r1' })
    expect(store.value).toBe('r2')
  })

  it('returns null without calling the server when nothing is stored', async () => {
    expect(await refreshSession()).toBeNull()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('clears storage when the server rejects the refresh token', async () => {
    store.value = 'expired'
    fetchMock.mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: '' } }))

    expect(await refreshSession()).toBeNull()
    expect(store.value).toBeNull()
  })

  it('keeps the token when there is no network (driver is not logged out offline)', async () => {
    store.value = 'r1'
    fetchMock.mockRejectedValueOnce(new TypeError('Network request failed'))

    await expect(refreshSession()).rejects.toMatchObject({ code: 'network_error' })
    expect(store.value).toBe('r1')
  })

  it('refreshes on 401 and retries; reports lost session if refresh fails', async () => {
    await saveTokens(tokens('a1', 'r1') as never)
    fetchMock
      .mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: '' } }))
      .mockResolvedValueOnce(json(200, tokens('a2', 'r2')))
      .mockResolvedValueOnce(json(200, { ok: true }))

    expect(await api('/me')).toEqual({ ok: true })
    expect(fetchMock.mock.calls[2][1].headers.Authorization).toBe('Bearer a2')

    const lost = jest.fn()
    setOnSessionLost(lost)
    fetchMock
      .mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: 'Требуется вход' } }))
      .mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: '' } }))

    await expect(api('/me')).rejects.toMatchObject({ status: 401 })
    expect(lost).toHaveBeenCalledTimes(1)
  })
})
