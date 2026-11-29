import { api } from '../../api/client'
import type { LocationValue, Point } from '../../api/geo'

export interface ShiftItem {
  id: string
  employee_id: string
  full_name: string
  phone: string
  position: string | null
  exit_time: string
  point: Point
  home_note: string | null
  override: boolean
  override_note: string | null
  added_late: boolean
}

export interface Shift {
  venue_id: string
  venue_name: string
  shift_date: string
  needed: boolean | null
  expected_people: number | null
  cars_hint: number | null
  answered_at: string | null
  answered_late: boolean
  answer_state: 'on_time' | 'late' | 'closed'
  can_answer: boolean
  can_add: boolean
  can_change: boolean
  answer_deadline: string
  list_deadline: string
  quick_times: string[]
  items: ShiftItem[]
}

const base = (venueId: string) => `/venues/${venueId}/shifts/today`

export const getShift = (venueId: string) => api<Shift>(base(venueId))

export const answerShift = (venueId: string, needed: boolean, expectedPeople: number | null) =>
  api<Shift>(`${base(venueId)}/answer`, {
    method: 'PUT',
    body: { needed, expected_people: needed ? expectedPeople : null },
  })

export interface ItemChange {
  exit_time: string
  override: LocationValue | null
  override_note: string | null
}

export const addItem = (venueId: string, employeeId: string, change: ItemChange) =>
  api<Shift>(`${base(venueId)}/items`, {
    method: 'POST',
    body: { employee_id: employeeId, ...change },
  })

export const updateItem = (itemId: string, change: ItemChange) =>
  api<Shift>(`/shift-items/${itemId}`, { method: 'PATCH', body: change })

export const cancelItem = (itemId: string) =>
  api<Shift>(`/shift-items/${itemId}/cancel`, { method: 'POST' })
