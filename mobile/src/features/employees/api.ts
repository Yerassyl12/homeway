import { api } from '../../api/client'
import type { LocationSource, LocationValue, Point } from '../../api/geo'

export interface VenueBrief {
  id: string
  name: string
}

export interface Employee {
  id: string
  venue_id: string
  venue_name: string
  full_name: string
  phone: string
  position: string | null
  home: Point
  home_note: string | null
  location_source: LocationSource
  source_link: string | null
  is_active: boolean
}

export interface EmployeeInput {
  full_name: string
  phone: string
  position: string | null
  home: LocationValue
  home_note: string | null
}

export function myVenues() {
  return api<VenueBrief[]>('/me/venues')
}

export function listEmployees(venueId: string, q: string) {
  const params = new URLSearchParams({ limit: '200' })
  if (q.trim()) params.set('q', q.trim())
  return api<{ items: Employee[]; total: number }>(`/venues/${venueId}/employees?${params}`)
}

export function getEmployee(id: string) {
  return api<Employee>(`/employees/${id}`)
}

export function createEmployee(venueId: string, body: EmployeeInput) {
  return api<Employee>(`/venues/${venueId}/employees`, { method: 'POST', body })
}

export function updateEmployee(id: string, body: EmployeeInput) {
  return api<Employee>(`/employees/${id}`, { method: 'PATCH', body })
}

export function removeEmployee(id: string) {
  return api<Employee>(`/employees/${id}/deactivate`, { method: 'POST' })
}
