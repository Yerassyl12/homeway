/** Время в API — UTC; на экране — Алматы. */
const almaty = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Asia/Almaty',
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

export function formatAlmaty(isoUtc: string): string {
  return almaty.format(new Date(isoUtc))
}

/** Дата из <input type="date"> (как день в Алматы) → начало этого дня в UTC ISO. */
export function almatyDayStartUtc(date: string): string {
  return new Date(`${date}T00:00:00+05:00`).toISOString()
}

/** Начало следующего дня — для фильтра «по дату включительно». */
export function almatyNextDayStartUtc(date: string): string {
  const start = new Date(`${date}T00:00:00+05:00`)
  return new Date(start.getTime() + 24 * 3600 * 1000).toISOString()
}
