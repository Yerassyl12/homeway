import type { ReactNode } from 'react'
import { Redirect } from 'expo-router'
import type { UserOut } from '../../api/client'
import { routeFor } from './routing'
import { useSession } from './session'

/** Пускает в раздел только нужную роль; остальных отправляет по их маршруту. */
export function RoleGuard({ role, children }: { role: UserOut['role']; children: ReactNode }) {
  const { status, user } = useSession()
  if (status === 'authenticated' && user?.role === role && !user.must_change_password) {
    return <>{children}</>
  }
  if (status === 'loading') return null
  return <Redirect href={routeFor(status, user) ?? '/'} />
}
