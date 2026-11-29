/** Примерно машин: в легковую — 4 человека. */
export function carsFor(people: number): number {
  return Math.max(1, Math.ceil(people / 4))
}

/** «осталось 2 ч 15 мин» до срока; null — срок прошёл. */
export function timeLeft(deadlineIso: string, now: Date = new Date()): string | null {
  const minutes = Math.floor((new Date(deadlineIso).getTime() - now.getTime()) / 60_000)
  if (minutes <= 0) return null
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return h > 0 ? `${h} ч ${m} мин` : `${m} мин`
}

/** «28 ноября» из «2026-11-28». */
export function shiftTitle(date: string): string {
  const months = [
    'января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
    'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря',
  ]
  const [, month, day] = date.split('-').map(Number)
  return `${day} ${months[month - 1]}`
}

const HHMM = /^([01]?\d|2[0-3]):[0-5]\d$/

export function isTime(value: string): boolean {
  return HHMM.test(value.trim())
}

/** Последнее выбранное время — предлагаем следующему человеку (кухня, потом зал). */
let lastTime: string | null = null
export const rememberTime = (t: string) => {
  lastTime = t
}
export const suggestedTime = (quick: string[]) => lastTime ?? quick[Math.floor(quick.length / 2)]
