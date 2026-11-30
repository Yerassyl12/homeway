import { api, apiBlob } from '../../api/client'
import type { LocationSource, LocationValue, Point } from '../../api/geo'
import type { Page } from '../venues/api'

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
  created_at: string
  updated_at: string
}

export interface EmployeeInput {
  full_name: string
  phone: string
  position: string | null
  home: LocationValue
  home_note: string | null
}

export interface EmployeeFilters {
  venueId: string
  q: string
  active: 'true' | 'false'
  offset: number
}

export const PAGE_SIZE = 50

export function listEmployees(filters: EmployeeFilters) {
  const params = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String(filters.offset),
    active: filters.active,
  })
  if (filters.venueId) params.set('venue_id', filters.venueId)
  if (filters.q.trim()) params.set('q', filters.q.trim())
  return api<Page<Employee>>(`/employees?${params}`)
}

export function createEmployee(venueId: string, body: EmployeeInput) {
  return api<Employee>(`/venues/${venueId}/employees`, { method: 'POST', body })
}

export function updateEmployee(id: string, body: EmployeeInput) {
  return api<Employee>(`/employees/${id}`, { method: 'PATCH', body })
}

export function setEmployeeActive(id: string, active: boolean) {
  return api<Employee>(`/employees/${id}/${active ? 'activate' : 'deactivate'}`, {
    method: 'POST',
  })
}

export interface ImportRow {
  row: number
  venue_name: string
  full_name: string
  phone: string
  venue_id: string | null
  employee: EmployeeInput | null
  errors: string[]
  warnings: string[]
}

export const importTemplate = () => apiBlob('/employees/import/template')

export function previewImport(file: File) {
  const form = new FormData()
  form.append('file', file)
  return api<{ rows: ImportRow[]; ready: number }>('/employees/import/preview', {
    method: 'POST',
    body: form,
  })
}

export const importEmployees = (rows: ImportRow[]) =>
  api<{ created: number }>('/employees/import', {
    method: 'POST',
    body: {
      rows: rows
        .filter((r) => r.employee)
        .map((r) => ({ venue_id: r.venue_id, employee: r.employee })),
    },
  })
