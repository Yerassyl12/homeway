import { api } from '../../api/client'

export interface ArchiveTrip {
  shift_date: string
  run_id: string
  label: string
  venue_name: string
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
  people: { item_id: string; full_name: string; came: boolean | null }[]
}

/** Последние 30 смен: from/to — даты смен. */
export function period(now: Date, days = 30): { from: string; to: string } {
  const day = (d: Date) => new Date(d.getTime() + (5 - 8) * 3_600_000).toISOString().slice(0, 10)
  return { from: day(new Date(now.getTime() - (days - 1) * 86_400_000)), to: day(now) }
}

const query = (p: { from: string; to: string }) => `from=${p.from}&to=${p.to}`

export const myArchive = (p: { from: string; to: string }) =>
  api<ArchiveTrip[]>(`/me/archive?${query(p)}`)

export const venueArchive = (venueId: string, p: { from: string; to: string }) =>
  api<ArchiveTrip[]>(`/venues/${venueId}/archive?${query(p)}`)

/** Рейсы по сменам, новые сверху. */
export function byNight(trips: ArchiveTrip[]): { date: string; trips: ArchiveTrip[] }[] {
  const nights = new Map<string, ArchiveTrip[]>()
  for (const t of trips) nights.set(t.shift_date, [...(nights.get(t.shift_date) ?? []), t])
  return [...nights.entries()]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([date, list]) => ({ date, trips: list }))
}
