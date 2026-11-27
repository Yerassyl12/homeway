import type { UserOut } from '../../api/client'
import type { SessionStatus } from './session'

export type AppRoute =
  | '/login'
  | '/change-password'
  | '/wrong-platform'
  | '/driver/plan'
  | '/venue/staff'

/** Куда отправить пользователя после запуска или входа. null — ещё рано решать. */
export function routeFor(status: SessionStatus, user: UserOut | null): AppRoute | null {
  if (status === 'loading' || status === 'offline') return null
  if (status === 'anonymous' || !user) return '/login'
  if (user.role === 'company_admin') return '/wrong-platform'
  if (user.must_change_password) return '/change-password'
  return user.role === 'driver' ? '/driver/plan' : '/venue/staff'
}
