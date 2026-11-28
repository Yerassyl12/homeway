import { api, type UserOut } from '../../api/client'
import type { Point } from '../../api/geo'

export type VenueKind = 'restaurant' | 'mall' | 'other'

export interface Person {
  id: string
  full_name: string
  phone: string
}

export interface Venue {
  id: string
  name: string
  kind: VenueKind
  address_text: string
  pickup: Point
  pickup_note: string | null
  is_active: boolean
  admins: Person[]
  employees_count: number
  created_at: string
  updated_at: string
}

export interface VenueBrief {
  id: string
  name: string
}

export interface VenueInput {
  name: string
  kind: VenueKind
  address_text: string
  pickup: Point
  pickup_note: string | null
}

export interface Page<T> {
  items: T[]
  total: number
}

export const PAGE_SIZE = 50

export function listVenues(filters: { q: string; active: '' | 'true' | 'false'; offset: number }) {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(filters.offset) })
  if (filters.q.trim()) params.set('q', filters.q.trim())
  if (filters.active) params.set('active', filters.active)
  return api<Page<Venue>>(`/venues?${params}`)
}

/** Все активные заведения — для выпадающих списков. */
export function allVenues() {
  return api<Page<Venue>>('/venues?active=true&limit=200').then((p) => p.items)
}

export function createVenue(body: VenueInput) {
  return api<Venue>('/venues', { method: 'POST', body })
}

export function updateVenue(id: string, body: Partial<VenueInput>) {
  return api<Venue>(`/venues/${id}`, { method: 'PATCH', body })
}

export function setVenueAdmins(id: string, userIds: string[]) {
  return api<Venue>(`/venues/${id}/admins`, { method: 'PUT', body: { user_ids: userIds } })
}

export function setVenueActive(id: string, active: boolean) {
  return api<Venue>(`/venues/${id}/${active ? 'activate' : 'deactivate'}`, { method: 'POST' })
}

export function listVenueAdmins() {
  return api<Page<UserOut>>('/users?role=venue_admin&active=true&limit=200').then((p) => p.items)
}
