import { api } from '../../api/client'
import type { LocationValue, Point } from '../../api/geo'

export interface VenueSummary {
  venue_id: string
  venue_name: string
  answer: 'on_time' | 'late' | 'none'
  needed: boolean | null
  expected_people: number | null
  selected: number
  late_changes: number
  answered_at: string | null
}

export interface ShiftSummary {
  shift_date: string
  answer_deadline: string
  list_deadline: string
  venues: VenueSummary[]
}

export interface ShiftItem {
  id: string
  employee_id: string
  full_name: string
  phone: string
  position: string | null
  exit_time: string
  point: Point
  override: boolean
  override_note: string | null
  added_late: boolean
}

export interface VenueShift {
  venue_id: string
  venue_name: string
  shift_date: string
  needed: boolean | null
  expected_people: number | null
  cars_hint: number | null
  answered_late: boolean
  quick_times: string[]
  items: ShiftItem[]
}

export interface LateAnswer {
  venue_id: string
  venue_name: string
  needed: boolean | null
  expected_people: number | null
  answered_at: string
}

export interface DriverShift {
  driver_id: string
  full_name: string
  phone: string
  complete: boolean
  absent: boolean
  reason: string | null
  target: number | null
}

export const shiftSummary = (date: string) => api<ShiftSummary>(`/shifts/${date}`)

export const lateAnswers = (date: string, since: string) =>
  api<LateAnswer[]>(`/shifts/${date}/late?since=${encodeURIComponent(since)}`)

export const venueShift = (venueId: string, date: string) =>
  api<VenueShift>(`/venues/${venueId}/shifts/${date}`)

export const answerFor = (venueId: string, date: string, needed: boolean, people: number | null) =>
  api<VenueShift>(`/venues/${venueId}/shifts/${date}/answer`, {
    method: 'PUT',
    body: { needed, expected_people: needed ? people : null },
  })

export interface ItemChange {
  exit_time: string
  override?: LocationValue | null
  override_note?: string | null
}

export const addItem = (venueId: string, date: string, employeeId: string, change: ItemChange) =>
  api<VenueShift>(`/venues/${venueId}/shifts/${date}/items`, {
    method: 'POST',
    body: { employee_id: employeeId, ...change },
  })

export const updateItem = (itemId: string, change: Partial<ItemChange>) =>
  api<VenueShift>(`/shift-items/${itemId}`, { method: 'PATCH', body: change })

export const cancelItem = (itemId: string) =>
  api<VenueShift>(`/shift-items/${itemId}/cancel`, { method: 'POST' })

export const shiftDrivers = (date: string) => api<DriverShift[]>(`/shifts/${date}/drivers`)

export const setAbsent = (date: string, driverId: string, reason: string) =>
  api<void>(`/shifts/${date}/absences/${driverId}`, { method: 'PUT', body: { reason } })

export const clearAbsent = (date: string, driverId: string) =>
  api<void>(`/shifts/${date}/absences/${driverId}`, { method: 'DELETE' })

export const setTarget = (date: string, driverId: string, trips: number | null) =>
  trips === null
    ? api<void>(`/shifts/${date}/targets/${driverId}`, { method: 'DELETE' })
    : api<void>(`/shifts/${date}/targets/${driverId}`, { method: 'PUT', body: { trips } })

/** Дата смены «сегодня» по Алматы: до 08:00 — ещё вчерашняя смена. */
export function todayShift(now: Date = new Date()): string {
  const almaty = new Date(now.getTime() + 5 * 3600_000 - 8 * 3600_000)
  return almaty.toISOString().slice(0, 10)
}
