import type { UserOut } from '../api/client'
import { routeFor } from '../features/auth/routing'

function user(role: UserOut['role'], mustChange = false): UserOut {
  return {
    id: 'u1',
    phone: '+77010000000',
    full_name: 'Тест',
    role,
    is_active: true,
    must_change_password: mustChange,
    created_at: '2026-11-27T10:00:00Z',
    last_login_at: null,
  }
}

describe('routeFor', () => {
  it('waits while loading or offline', () => {
    expect(routeFor('loading', null)).toBeNull()
    expect(routeFor('offline', null)).toBeNull()
  })

  it('sends anonymous users to login', () => {
    expect(routeFor('anonymous', null)).toBe('/login')
  })

  it('sends each role to its own section', () => {
    expect(routeFor('authenticated', user('driver'))).toBe('/driver/plan')
    expect(routeFor('authenticated', user('venue_admin'))).toBe('/venue/staff')
  })

  it('tells company admins to use the web panel', () => {
    expect(routeFor('authenticated', user('company_admin'))).toBe('/wrong-platform')
    expect(routeFor('authenticated', user('company_admin', true))).toBe('/wrong-platform')
  })

  it('forces temporary password change first', () => {
    expect(routeFor('authenticated', user('driver', true))).toBe('/change-password')
    expect(routeFor('authenticated', user('venue_admin', true))).toBe('/change-password')
  })
})
