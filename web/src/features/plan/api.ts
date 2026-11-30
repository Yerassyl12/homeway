import { api, ApiError } from '../../api/client'

export interface PlanStop {
  item_id: string
  full_name: string
  eta: string
}

export interface PlanTrip {
  id: string
  label: string
  venue_name: string
  driver_id: string | null
  arrive_at: string
  ready_at: string
  end_at: string
  distance_m: number
  stops: PlanStop[]
}

export interface PlanDriver {
  driver_id: string
  full_name: string
  promised: number | null
  target: number | null
  trips_count: number
  venues: { venue_id: string; venue_name: string; trips: number }[]
  trips: PlanTrip[]
}

export interface Plan {
  id: string
  kind: 'preliminary' | 'final'
  status: 'draft' | 'published'
  version: number
  built_at: string
  published_at: string | null
  outdated: boolean
  warnings: string[]
  can_rebuild: boolean
  edits: number
  drivers: PlanDriver[]
  uncovered: PlanTrip[]
}

export interface Recommendation {
  id: string
  title: string
  effects: string[]
  uncovered: number
}

/** План смены; null — его ещё не строили. */
export const getPlan = (date: string) =>
  api<Plan>(`/shifts/${date}/plan`).catch((e: unknown) => {
    if (e instanceof ApiError && e.code === 'plan_not_found') return null
    throw e
  })

export const buildPlan = (date: string, kind: Plan['kind'], discardEdits = false) =>
  api<Plan>(`/shifts/${date}/plans/${kind}${discardEdits ? '?discard_edits=true' : ''}`, {
    method: 'POST',
  })

export const publishPlan = (id: string) =>
  api<Plan>(`/plans/${id}/publish`, { method: 'POST', body: { force: false } })

export const getRecommendations = (date: string) =>
  api<Recommendation[]>(`/shifts/${date}/recommendations`)

export const applyRecommendation = (id: string) =>
  api<Plan>(`/recommendations/${id}/apply`, { method: 'POST' })

export const nobodyCame = (tripId: string) =>
  api<Recommendation[]>(`/plan-trips/${tripId}/nobody-came`, { method: 'POST' })
