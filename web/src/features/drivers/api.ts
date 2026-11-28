import { api, apiBlob } from '../../api/client'
import type { LocationSource, LocationValue, Point } from '../../api/geo'
import type { Page, VenueBrief } from '../venues/api'

export interface Vehicle {
  id: string
  plate: string
  plate_display: string
  make_model: string
  color: string
  seats: 4 | 6
  has_photo: boolean
  updated_at: string
}

export interface Driver {
  id: string
  full_name: string
  phone: string
  is_active: boolean
  home: Point | null
  home_note: string | null
  location_source: LocationSource | null
  source_link: string | null
  notes: string | null
  preferred_venues: VenueBrief[]
  vehicle: Vehicle | null
  complete: boolean
}

export const PAGE_SIZE = 50

export function listDrivers(filters: { q: string; complete: '' | 'true' | 'false'; offset: number }) {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(filters.offset) })
  if (filters.q.trim()) params.set('q', filters.q.trim())
  if (filters.complete) params.set('complete', filters.complete)
  return api<Page<Driver>>(`/drivers?${params}`)
}

export function putProfile(
  id: string,
  body: {
    home: LocationValue | null
    home_note: string | null
    notes: string | null
    preferred_venue_ids: string[]
  },
) {
  return api<Driver>(`/drivers/${id}/profile`, { method: 'PUT', body })
}

export function putVehicle(
  id: string,
  body: { plate: string; make_model: string; color: string; seats: number },
) {
  return api<Driver>(`/drivers/${id}/vehicle`, { method: 'PUT', body })
}

export function putVehiclePhoto(id: string, file: File) {
  const form = new FormData()
  form.append('photo', file)
  return api<Driver>(`/drivers/${id}/vehicle/photo`, { method: 'PUT', body: form })
}

export function vehiclePhoto(vehicleId: string) {
  return apiBlob(`/vehicles/${vehicleId}/photo`)
}
