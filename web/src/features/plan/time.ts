const hhmm = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Asia/Almaty',
  hour: '2-digit',
  minute: '2-digit',
})

export const time = (iso: string) => hhmm.format(new Date(iso))

/** «01:30» смены 1 декабря — это уже 2 декабря: время до полудня относится к следующему дню. */
export function shiftMoment(date: string, clock: string): string {
  const start = new Date(`${date}T${clock}:00+05:00`)
  const nextDay = Number(clock.slice(0, 2)) < 12 ? 24 * 3600 * 1000 : 0
  return new Date(start.getTime() + nextDay).toISOString()
}

export const tripName = (trip: { arrive_at: string; label: string }) =>
  `${time(trip.arrive_at)} ${trip.label}`
