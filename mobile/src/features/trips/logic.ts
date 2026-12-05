/** Чистая логика экрана водителя: что показать и что отправить. Без React и сети. */
import type { Kind, Press, Shift, Step, Trip } from './types'

/** Сколько нажатие можно отменить. «Еду» и «Выезжаем» открывают 2GIS — надо успеть вернуться. «Не могу» — срочно. */
export const undoMs = (kind: Kind) =>
  kind === 'stop' ? 0 : kind === 'head' || kind === 'depart' ? 30_000 : 10_000

const TARGET: Record<Exclude<Kind, 'stop'>, Step> = {
  head: 'heading',
  arrive: 'waiting',
  depart: 'driving',
  nobody: 'cancelled',
  finish: 'done',
}
export const isActive = (step: Step | null) =>
  step === 'heading' || step === 'waiting' || step === 'driving'

/** Смена «сегодня» по Алматы: до 08:00 утра идёт ещё вчерашняя. */
export function currentShift(now: Date): string {
  return new Date(now.getTime() + (5 - 8) * 3_600_000).toISOString().slice(0, 10)
}

/** «23:05» по Алматы (UTC+5), какой бы пояс ни стоял в телефоне. */
export function hhmm(iso: string): string {
  return new Date(new Date(iso).getTime() + 5 * 3_600_000).toISOString().slice(11, 16)
}

/** «14:05» — сколько осталось; null — время вышло. */
export function countdown(until: string, now: number): string | null {
  const s = Math.ceil((new Date(until).getTime() - now) / 1000)
  if (s <= 0) return null
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** Рейсы с учётом нажатий, которые ещё не ушли на сервер. */
export function withQueue(trips: Trip[], queue: Press[]): Trip[] {
  let out = trips
  for (const p of queue) {
    out = out.map((t) => {
      if (t.run_id !== p.run_id) {
        // Начал следующий рейс — прошлый, который вёз, закрывается сам.
        return p.kind === 'head' && t.step === 'driving' ? { ...t, step: 'done' as const } : t
      }
      if (p.kind === 'stop') return { ...t, stopped: true }
      if (p.sent) return { ...t, has_photo: true }
      return {
        ...t,
        step: TARGET[p.kind],
        stopped: false,
        has_photo: t.has_photo || p.photo !== null,
        stops:
          p.kind === 'depart' || p.kind === 'nobody'
            ? t.stops.map((s) => ({ ...s, came: p.came.includes(s.item_id) }))
            : t.stops,
      }
    })
  }
  return out
}

/** Текущий рейс: который идёт, иначе ближайший незаконченный. */
export function currentTrip(trips: Trip[]): Trip | null {
  return trips.find((t) => isActive(t.step)) ?? trips.find((t) => t.step === null) ?? null
}

export interface WaitState {
  timeUp: boolean
  canDepart: boolean
  canNobody: boolean
}

export function waiting(trip: Trip, came: string[], now: number): WaitState {
  const timeUp = now >= new Date(trip.wait_until).getTime()
  const all = trip.stops.every((s) => came.includes(s.item_id))
  return {
    timeUp,
    canDepart: came.length > 0 && (all || timeUp),
    canNobody: timeUp && came.length === 0,
  }
}

/** Что отправить сейчас: подряд от начала очереди, до первого фото включительно. */
export function nextBatch(queue: Press[], now: number): { events: Press[]; photo: Press | null } {
  const events: Press[] = []
  for (const p of queue) {
    if (new Date(p.send_after).getTime() > now) break
    if (!p.sent) events.push(p)
    if (p.photo) return { events, photo: p }
  }
  return { events, photo: null }
}

/** Последнее нажатие, которое ещё можно отменить. */
export function undoable(queue: Press[], now: number): Press | null {
  const last = queue.at(-1)
  return last && !last.sent && new Date(last.send_after).getTime() > now ? last : null
}

export interface Answer {
  id: string
  accepted: boolean
  message?: string | null
}

/** Очередь после ответа сервера и причины отказов (их показываем водителю). */
export function afterAnswer(
  queue: Press[],
  answers: Answer[],
): { queue: Press[]; refused: string[]; dropped: Press[] } {
  const by = new Map(answers.map((a) => [a.id, a]))
  const refused: string[] = []
  const dropped: Press[] = []
  const next: Press[] = []
  for (const p of queue) {
    const a = by.get(p.id)
    if (!a) next.push(p)
    else if (!a.accepted) {
      if (a.message) refused.push(a.message)
      dropped.push(p)
    } else if (p.photo) next.push({ ...p, sent: true })
  }
  return { queue: next, refused, dropped }
}

/** Маршрут в 2GIS от места водителя: долгота, широта. */
export const gisApp = (p: { lat: number; lon: number }) =>
  `dgis://2gis.ru/routeSearch/rsType/car/to/${p.lon},${p.lat}`
export const gisWeb = (p: { lat: number; lon: number }) =>
  `https://2gis.kz/almaty/directions/points/%7C${p.lon}%2C${p.lat}`

/** Кого ещё везти, по порядку высадки: без «не вышел» и без уже высаженных. */
export const toDrop = (trip: Trip) => trip.stops.filter((s) => s.came !== false && !s.dropped_at)

const MAX_ROUTE_POINTS = 10

/**
 * Весь маршрут одной ссылкой 2GIS: заведение → дома по порядку → следующее заведение
 * (если есть следующий рейс). В пути (driving) — от места водителя: первая точка пустая.
 * Формат ссылки — как у кнопки «2GIS» (точки через «|», долгота,широта).
 */
export function routeLink(trip: Trip, next: Trip | null): string {
  const homes = toDrop(trip).map((s) => s.point)
  const start = trip.step === 'driving' ? [] : [trip.pickup]
  const end = next ? [next.pickup] : []
  const points = [...start, ...homes, ...end].slice(0, MAX_ROUTE_POINTS)
  const parts = points.map((p) => `${p.lon}%2C${p.lat}`)
  return `https://2gis.kz/almaty/directions/points/${trip.step === 'driving' ? '%7C' : ''}${parts.join('%7C')}`
}

/** «Выезжаем»: маршрут от заведения через дома тех, кого отметили «вышел». */
export const departLink = (trip: Trip, came: string[], next: Trip | null) =>
  routeLink(
    { ...trip, step: 'waiting', stops: trip.stops.map((s) => ({ ...s, came: came.includes(s.item_id) })) },
    next,
  )

/** Показывать ли сохранённые рейсы: они должны быть от той же смены. */
export const sameShift = (saved: Shift | null, date: string) =>
  saved && saved.shift_date === date ? saved : null
