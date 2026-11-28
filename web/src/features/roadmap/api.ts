import { api } from '../../api/client'
import type { Point } from '../../api/geo'

export type Until = 'morning' | 'date' | 'forever'

export interface Closure {
  id: string
  center: Point
  radius_m: number
  reason: string
  source: 'company_admin' | 'driver'
  starts_at: string
  ends_at: string | null
  ended_at: string | null
  active: boolean
  created_by_name: string | null
}

export interface ClosureInput {
  center: Point
  radius_m: number
  reason: string
  until: Until
  ends_at: string | null
}

export interface RouteResult {
  duration_s: number
  distance_m: number
  legs: { duration_s: number; distance_m: number }[]
  geometry: string
  closures_considered: number
}

export interface RoutingStatus {
  available: boolean
  version: string | null
  map_date: string | null
  active_closures: number
}

export const routingStatus = () => api<RoutingStatus>('/routing/status')

export const listClosures = (state: 'active' | 'past') =>
  api<Closure[]>(`/road-closures?state=${state}`)

export const createClosure = (body: ClosureInput) =>
  api<Closure>('/road-closures', { method: 'POST', body })

export const endClosure = (id: string) =>
  api<Closure>(`/road-closures/${id}/end`, { method: 'POST' })

export const checkRoute = (points: Point[]) =>
  api<RouteResult>('/routing/route', { method: 'POST', body: { points } })
