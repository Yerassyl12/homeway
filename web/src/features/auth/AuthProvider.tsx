import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import {
  api,
  refreshSession,
  setAccessToken,
  setOnSessionLost,
  type TokenOut,
  type UserOut,
} from '../../api/client'

import { AuthContext, type AuthStatus } from './useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<UserOut | null>(null)

  const applyTokens = useCallback((tokens: TokenOut | null) => {
    setAccessToken(tokens?.access_token ?? null)
    setUser(tokens?.user ?? null)
    setStatus(tokens ? 'authenticated' : 'anonymous')
  }, [])

  // При открытии страницы восстанавливаем сессию по httpOnly cookie.
  useEffect(() => {
    void refreshSession().then(applyTokens)
    setOnSessionLost(() => applyTokens(null))
    return () => setOnSessionLost(null)
  }, [applyTokens])

  const login = useCallback(
    async (phone: string, password: string) => {
      const tokens = await api<TokenOut>('/auth/login', {
        method: 'POST',
        body: { phone, password, client: 'web', device: navigator.userAgent.slice(0, 100) },
      })
      applyTokens(tokens)
    },
    [applyTokens],
  )

  const logout = useCallback(async () => {
    try {
      await api<void>('/auth/logout', { method: 'POST' })
    } finally {
      applyTokens(null)
    }
  }, [applyTokens])

  const changePassword = useCallback(async (current: string, next: string) => {
    const updated = await api<UserOut>('/auth/change-password', {
      method: 'POST',
      body: { current_password: current, new_password: next },
    })
    setUser(updated)
  }, [])

  const value = useMemo(
    () => ({ status, user, login, logout, changePassword }),
    [status, user, login, logout, changePassword],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
