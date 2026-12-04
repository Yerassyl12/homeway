import { api, apiBlob } from '../../api/client'

export interface ArchivePerson {
  item_id: string
  full_name: string
  came: boolean | null
}

export interface ArchiveTrip {
  shift_date: string
  run_id: string
  label: string
  venue_id: string
  venue_name: string
  driver_id: string | null
  driver_name: string | null
  car: string | null
  meeting_at: string
  distance_m: number | null
  step: string | null
  heading_at: string | null
  arrived_at: string | null
  departed_at: string | null
  finished_at: string | null
  by_admin: boolean
  people: ArchivePerson[]
}

export interface Totals {
  trips: number
  done: number
  cancelled: number
  not_marked: number
  people_planned: number
  people_came: number
  distance_km: number
}

export interface Summary {
  total: Totals
  drivers: (Totals & { driver_id: string; full_name: string })[]
  venues: (Totals & { venue_id: string; name: string })[]
}

export interface ArchiveFilters {
  from: string
  to: string
  driverId: string
  venueId: string
}

export function query(f: ArchiveFilters): string {
  const p = new URLSearchParams({ from: f.from, to: f.to })
  if (f.driverId) p.set('driver_id', f.driverId)
  if (f.venueId) p.set('venue_id', f.venueId)
  return p.toString()
}

export const archiveTrips = (f: ArchiveFilters) => api<ArchiveTrip[]>(`/archive/trips?${query(f)}`)
export const archiveSummary = (f: ArchiveFilters) => api<Summary>(`/archive/summary?${query(f)}`)
export const archiveExcel = (f: ArchiveFilters) => apiBlob(`/archive/export.xlsx?${query(f)}`)
