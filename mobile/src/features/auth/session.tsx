import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { unregisterPush } from '../push/register'
import type { ReactNode } from 'react'
import { Platform } from 'react-native'
import {
  ApiError,
  api,
  clearTokens,
  refreshSession,
  saveTokens,
  setOnSessionLost,
  type TokenOut,
  type UserOut,
} from '../../api/client'
import { tokenStorage } from '../../api/tokenStorage'
import { savedUser } from './savedUser'
import { forget as forgetGps } from '../gps/tracker'

export type SessionStatus = 'loading' | 'offline' | 'anonymous' | 'authenticated'

interface SessionState {
  status: SessionStatus
  user: UserOut | null
  restore: () => Promise<void>
  login: (phone: string, password: string) => Promise<void>
  logout: () => Promise<void>
  changePassword: (current: string, next: string) => Promise<void>
}

const SessionContext = createContext<SessionState | null>(null)

/** Нет связи при запуске: водитель работает с сохранёнными рейсами, остальным нужен сервер. */
async function offlineStart(
  e: unknown,
  setUser: (u: UserOut) => void,
  setStatus: (s: SessionStatus) => void,
): Promise<void> {
  if (!(e instanceof ApiError && e.code === 'network_error')) return setStatus('anonymous')
  const user = await savedUser.get()
  if (user?.role !== 'driver' || user.must_change_password) return setStatus('offline')
  setUser(user)
  setStatus('authenticated')
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<SessionStatus>('loading')
  const [user, setUser] = useState<UserOut | null>(null)

  const signOutLocally = useCallback(async () => {
    await clearTokens()
    await savedUser.clear()
    await forgetGps().catch(() => undefined)
    setUser(null)
    setStatus('anonymous')
  }, [])

  /** Входим по сохранённому refresh-токену — без пароля. Состояние меняется после ответа. */
  const loadSession = useCallback(
    () =>
      refreshSession().then(
        (tokens) => {
          setUser(tokens?.user ?? null)
          if (tokens) void savedUser.set(tokens.user)
          setStatus(tokens ? 'authenticated' : 'anonymous')
        },
        (e: unknown) => offlineStart(e, setUser, setStatus),
      ),
    [],
  )

  /** Кнопка «Повторить» на экране «нет связи». */
  const restore = useCallback(async () => {
    setStatus('loading')
    await loadSession()
  }, [loadSession])

  // При запуске приложения: восстановить сессию и подписаться на её потерю.
  useEffect(() => {
    let cancelled = false
    refreshSession().then(
      (tokens) => {
        if (cancelled) return
        setUser(tokens?.user ?? null)
        if (tokens) void savedUser.set(tokens.user)
        setStatus(tokens ? 'authenticated' : 'anonymous')
      },
      (e: unknown) => {
        if (!cancelled) void offlineStart(e, setUser, setStatus)
      },
    )
    setOnSessionLost(() => void signOutLocally())
    return () => {
      cancelled = true
      setOnSessionLost(null)
    }
  }, [signOutLocally])

  const login = useCallback(async (phone: string, password: string) => {
    const tokens = await api<TokenOut>('/auth/login', {
      method: 'POST',
      body: { phone, password, client: 'mobile', device: `${Platform.OS} ${Platform.Version}` },
    })
    await saveTokens(tokens)
    await savedUser.set(tokens.user)
    setUser(tokens.user)
    setStatus('authenticated')
  }, [])

  const logout = useCallback(async () => {
    const refreshToken = await tokenStorage.get()
    try {
      if (refreshToken) {
        await unregisterPush().catch(() => undefined)
        await api<void>('/auth/logout', { method: 'POST', body: { refresh_token: refreshToken } })
      }
    } catch {
      // Даже без сети выходим локально.
    } finally {
      await signOutLocally()
    }
  }, [signOutLocally])

  const changePassword = useCallback(async (current: string, next: string) => {
    const updated = await api<UserOut>('/auth/change-password', {
      method: 'POST',
      body: { current_password: current, new_password: next },
    })
    await savedUser.set(updated)
    setUser(updated)
  }, [])

  const value = useMemo(
    () => ({ status, user, restore, login, logout, changePassword }),
    [status, user, restore, login, logout, changePassword],
  )
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession(): SessionState {
  const ctx = useContext(SessionContext)
  if (!ctx) throw new Error('useSession вне SessionProvider')
  return ctx
}
