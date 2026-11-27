import { api, type UserOut } from '../../api/client'

export type Role = UserOut['role']

export interface UserFilters {
  q: string
  role: Role | ''
  active: '' | 'true' | 'false'
  offset: number
}

export const PAGE_SIZE = 50

export function listUsers(filters: UserFilters) {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(filters.offset) })
  if (filters.q.trim()) params.set('q', filters.q.trim())
  if (filters.role) params.set('role', filters.role)
  if (filters.active) params.set('active', filters.active)
  return api<{ items: UserOut[]; total: number }>(`/users?${params}`)
}

export function createUser(body: { phone: string; full_name: string; role: Role }) {
  return api<{ user: UserOut; temp_password: string }>('/users', { method: 'POST', body })
}

export function resetPassword(id: string) {
  return api<{ temp_password: string }>(`/users/${id}/reset-password`, { method: 'POST' })
}

export function setActive(id: string, active: boolean) {
  return api<UserOut>(`/users/${id}/${active ? 'activate' : 'deactivate'}`, { method: 'POST' })
}
