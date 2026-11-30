import { api, ApiError } from '../../api/client'
import type { Plan } from './api'

export interface DraftPerson {
  item_id: string
  full_name: string
  exit_at: string
  venue_id: string
}

export interface DraftTrip {
  id: string
  label: string
  venue_id: string
  venue_name: string
  driver_id: string | null
  arrive_at: string
  ready_at: string
  end_at: string
  distance_m: number
  state: 'planned' | 'started' | 'finished'
  edited: boolean
  stops: { item_id: string; full_name: string; exit_at: string; eta: string }[]
}

export interface Draft {
  id: string
  revision: number
  base_version: number
  base_published: boolean
  updated_by: string
  updated_at: string
  undo: string | null
  trips: DraftTrip[]
  drivers: {
    driver_id: string
    full_name: string
    seats: number | null
    working: boolean
    trips_count: number
  }[]
  venues: { venue_id: string; name: string }[]
  loose: DraftPerson[]
  changes: string[]
  warnings: { text: string; trip_ids: string[]; new: boolean }[]
}

export interface Candidate {
  driver_id: string
  full_name: string
  trips_count: number
  drive_s: number | null
  reasons: string[]
  possible: boolean
}

export type Change =
  | { kind: 'assign'; trip_id: string; driver_id: string | null }
  | { kind: 'swap'; trip_id: string; other_id: string }
  | { kind: 'move'; item_id: string; other_id: string | null }
  | { kind: 'order'; trip_id: string; item_ids: string[] }
  | { kind: 'delete'; trip_id: string }
  | {
      kind: 'add'
      venue_id: string
      item_ids: string[]
      driver_id: string | null
      arrive_at: string | null
    }

/** Черновик правок; null — никто не правит (или правки уже опубликовали). */
export const getDraft = (date: string) =>
  api<Draft>(`/shifts/${date}/draft`).catch((e: unknown) => {
    if (e instanceof ApiError && e.code === 'draft_not_found') return null
    throw e
  })

export const openDraft = (date: string) => api<Draft>(`/shifts/${date}/draft`, { method: 'POST' })

export const changeDraft = (draft: Draft, change: Change) =>
  api<Draft>(`/drafts/${draft.id}/changes`, {
    method: 'POST',
    body: { revision: draft.revision, ...change },
  })

export const undoDraft = (draft: Draft) =>
  api<Draft>(`/drafts/${draft.id}/undo`, { method: 'POST', body: { revision: draft.revision } })

export const candidates = (draft: Draft, tripId: string) =>
  api<Candidate[]>(`/drafts/${draft.id}/trips/${tripId}/drivers`)

export const publishDraft = (draft: Draft, confirmed: string[]) =>
  api<Plan>(`/drafts/${draft.id}/publish`, {
    method: 'POST',
    body: { revision: draft.revision, confirmed },
  })

export const discardDraft = (draft: Draft) =>
  api<void>(`/drafts/${draft.id}`, { method: 'DELETE' })
