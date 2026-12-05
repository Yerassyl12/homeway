import { api } from '../../api/client'
import { t } from '../../strings'

export interface Position {
  driver_id: string
  full_name: string
  lat: number
  lon: number
  at: string
  age_s: number
  on_shift: boolean
}

const m = t.map

export const positions = (date: string) => api<Position[]>(`/shifts/${date}/positions`)

/** Цвет метки: свежая точка — синяя, GPS пропал — красная, смена окончена — серая. */
export function color(p: Position): string {
  if (!p.on_shift) return '#8a94a3'
  return p.age_s > 120 ? '#c93c37' : '#1f6feb'
}

export function age(seconds: number): string {
  if (seconds < 60) return m.secondsAgo(seconds)
  if (seconds < 3600) return m.minutesAgo(Math.floor(seconds / 60))
  return m.hoursAgo(Math.floor(seconds / 3600))
}

/** Что показать в окошке водителя на карте. */
export interface DriverInfo {
  id: string
  name: string
  lat: number
  lon: number
  color: string
  status: string
  trip: string | null
  seen: string
  lost: boolean
}

interface LiveRunBrief {
  driver_id: string | null
  label?: string
  step: string | null
}

export function driverInfo(p: Position, runs: LiveRunBrief[], stepName: Record<string, string>): DriverInfo {
  const run = runs.find((r) => r.driver_id === p.driver_id && r.step && !['done', 'cancelled'].includes(r.step))
  const lost = p.on_shift && p.age_s > 120
  return {
    id: p.driver_id,
    name: p.full_name,
    lat: p.lat,
    lon: p.lon,
    color: color(p),
    status: !p.on_shift ? m.finished : run?.step ? (stepName[run.step] ?? run.step) : m.between,
    trip: p.on_shift ? run?.label || null : null,
    seen: age(p.age_s),
    lost,
  }
}

/** Окошко на карте: один водитель или список тех, кто стоит в одной точке. Только textContent — имена от людей. */
export function popupContent(drivers: DriverInfo[]): HTMLElement {
  const box = document.createElement('div')
  box.className = 'driver-popup'
  if (drivers.length > 1) {
    const head = document.createElement('div')
    head.className = 'driver-popup-head'
    head.textContent = m.here(drivers.length)
    box.append(head)
  }
  for (const d of drivers) {
    const item = document.createElement('div')
    item.className = 'driver-popup-item'
    const name = document.createElement('strong')
    name.textContent = d.name
    const status = document.createElement('div')
    status.textContent = d.trip ? `${d.status} · ${m.trip} ${d.trip}` : d.status
    const seen = document.createElement('div')
    seen.className = d.lost ? 'error small' : 'muted small'
    seen.textContent = `${m.seen}: ${d.seen}${d.lost ? ` — ${m.lost}` : ''}`
    item.append(name, status, seen)
    box.append(item)
  }
  return box
}
