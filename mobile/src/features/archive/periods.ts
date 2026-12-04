/** Периоды архива по датам смен: день, неделя (пн–вс), месяц. Чистые функции. */
import type { ArchiveTrip } from './api'

export type Mode = 'day' | 'week' | 'month' | 'all'

const MONTHS = [
  'январь', 'февраль', 'март', 'апрель', 'май', 'июнь',
  'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь',
]
const GEN = [
  'января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
  'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря',
]

const parse = (s: string) => new Date(`${s}T00:00:00Z`)
const iso = (d: Date) => d.toISOString().slice(0, 10)
const plus = (s: string, days: number) => {
  const d = parse(s)
  d.setUTCDate(d.getUTCDate() + days)
  return iso(d)
}

export interface Period {
  from: string
  to: string
}

/** Период режима, в который попадает смена `day`. */
export function periodOf(mode: Exclude<Mode, 'all'>, day: string): Period {
  if (mode === 'day') return { from: day, to: day }
  if (mode === 'week') {
    const monday = plus(day, -((parse(day).getUTCDay() + 6) % 7))
    return { from: monday, to: plus(monday, 6) }
  }
  const d = parse(day)
  const first = iso(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1)))
  const last = iso(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)))
  return { from: first, to: last }
}

/** Соседний период: step = -1 — раньше, +1 — позже. */
export function shift(mode: Exclude<Mode, 'all'>, p: Period, step: -1 | 1): Period {
  const day = step < 0 ? plus(p.from, -1) : plus(p.to, 1)
  return periodOf(mode, day)
}

export function title(mode: Exclude<Mode, 'all'>, p: Period): string {
  const f = parse(p.from)
  const t = parse(p.to)
  const dm = (d: Date) => `${d.getUTCDate()} ${GEN[d.getUTCMonth()]}`
  if (mode === 'day') return dm(f)
  if (mode === 'month') {
    const name = MONTHS[f.getUTCMonth()]
    return `${name[0].toUpperCase()}${name.slice(1)} ${f.getUTCFullYear()}`
  }
  return f.getUTCMonth() === t.getUTCMonth()
    ? `${f.getUTCDate()}–${dm(t)}`
    : `${dm(f)} – ${dm(t)}`
}

export interface Totals {
  trips: number
  done: number
  cancelled: number
  people: number
  km: number
}

export function totals(trips: ArchiveTrip[]): Totals {
  return {
    trips: trips.length,
    done: trips.filter((t) => t.step === 'done').length,
    cancelled: trips.filter((t) => t.step === 'cancelled').length,
    people: trips.reduce((n, t) => n + t.people.filter((p) => p.came).length, 0),
    km: Math.round(trips.reduce((n, t) => n + (t.distance_m ?? 0), 0) / 100) / 10,
  }
}

/** «Все»: страницы по 30 смен назад от сегодняшней. */
export function page(today: string, n: number): Period {
  const to = plus(today, -30 * n)
  return { from: plus(to, -29), to }
}
