import { ApiError } from '../api/client'
import {
  afterAnswer, countdown, currentShift, currentTrip, gisApp, hhmm, nextBatch, departLink, routeLink, toDrop, undoable, waiting,
  withQueue,
  type Answer,
} from '../features/trips/logic'
import { Outbox, type OutboxDeps } from '../features/trips/outbox'
import type { Press, Trip } from '../features/trips/types'

jest.mock('../api/tokenStorage', () => ({ tokenStorage: {} }))

const T = Date.parse('2026-12-01T18:00:00Z') // 23:00 Алматы
const stop = (id: string) => ({
  item_id: id, full_name: id, phone: null, point: { lat: 43.2, lon: 76.9 }, note: null, eta: '', came: null,
})
const trip = (id: string, step: Trip['step'] = null): Trip => ({
  run_id: id, label: id, venue_name: 'Алма', pickup: { lat: 43.2, lon: 76.9 }, pickup_note: null,
  arrive_at: '2026-12-01T17:55:00Z', meeting_at: '2026-12-01T18:00:00Z', wait_until: '2026-12-01T18:15:00Z',
  end_at: '', step, has_photo: false, by_admin: false, stopped: false, stops: [stop('a'), stop('b')],
})
const p = (id: string, kind: Press['kind'], more: Partial<Press> = {}): Press => ({
  id, run_id: 't1', kind, at: '', send_after: new Date(T).toISOString(), came: [], reason: null, photo: null, ...more,
})

describe('driver screen logic', () => {
  it('shift date: before 08:00 Almaty it is still yesterday', () => {
    expect(currentShift(new Date('2026-12-02T02:59:00Z'))).toBe('2026-12-01') // 07:59
    expect(currentShift(new Date('2026-12-02T03:00:00Z'))).toBe('2026-12-02') // 08:00
    expect(hhmm('2026-12-01T18:05:00Z')).toBe('23:05')
  })

  it('countdown', () => {
    expect(countdown('2026-12-01T18:15:00Z', T)).toBe('15:00')
    expect(countdown('2026-12-01T18:15:00Z', T + 899_500)).toBe('0:01')
    expect(countdown('2026-12-01T18:15:00Z', T + 900_000)).toBeNull()
  })

  it('timer counts from the meeting time, leaving earlier only with everybody', () => {
    const t = trip('t1', 'waiting')
    expect(waiting(t, [], T)).toEqual({ timeUp: false, canDepart: false, canNobody: false })
    expect(waiting(t, ['a'], T).canDepart).toBe(false)
    expect(waiting(t, ['a', 'b'], T - 300_000).canDepart).toBe(true)
    const after = T + 15 * 60_000
    expect(waiting(t, ['a'], after)).toEqual({ timeUp: true, canDepart: true, canNobody: false })
    expect(waiting(t, [], after)).toEqual({ timeUp: true, canDepart: false, canNobody: true })
  })

  it('shows presses that have not reached the server yet', () => {
    const [t] = withQueue([trip('t1')], [p('1', 'head'), p('2', 'arrive', { photo: 'f' }), p('3', 'depart', { came: ['a'] })])
    expect(t.step).toBe('driving')
    expect(t.has_photo).toBe(true)
    expect(t.stops.map((s) => s.came)).toEqual([true, false])
    expect(withQueue([trip('t1', 'heading')], [p('1', 'stop')])[0].stopped).toBe(true)
  })

  it('a sent press waiting for its photo does not roll the step back', () => {
    const [t] = withQueue([trip('t1', 'driving')], [p('1', 'arrive', { photo: 'f', sent: true })])
    expect(t.step).toBe('driving')
  })

  it('starting the next trip closes the one being driven', () => {
    const out = withQueue([trip('t0', 'driving'), trip('t1')], [p('1', 'head')])
    expect(out.map((t) => t.step)).toEqual(['done', 'heading'])
    expect(currentTrip(out)?.run_id).toBe('t1')
    expect(currentTrip([trip('x', 'done'), trip('y')])?.run_id).toBe('y')
    expect(currentTrip([trip('x', 'cancelled')])).toBeNull()
  })

  it('sends in order, stops at a photo and at a press that can still be undone', () => {
    const later = new Date(T + 1).toISOString()
    const q = [p('1', 'head'), p('2', 'arrive', { photo: 'f' }), p('3', 'depart')]
    expect(nextBatch(q, T).events.map((e) => e.id)).toEqual(['1', '2'])
    expect(nextBatch(q, T).photo?.id).toBe('2')
    expect(nextBatch([p('1', 'head', { send_after: later }), p('2', 'arrive')], T).events).toEqual([])
    expect(undoable([p('1', 'head', { send_after: later })], T)?.id).toBe('1')
    expect(undoable([p('1', 'head')], T)).toBeNull()
  })

  it('refused presses disappear with a reason', () => {
    const r = afterAnswer([p('1', 'head'), p('2', 'arrive', { photo: 'f' }), p('3', 'depart')], [
      { id: '1', accepted: false, message: 'Рейс передан' },
      { id: '2', accepted: true },
    ])
    expect(r.refused).toEqual(['Рейс передан'])
    expect(r.queue.map((x) => [x.id, x.sent])).toEqual([['2', true], ['3', undefined]])
  })

  it('2GIS takes longitude first', () => {
    expect(gisApp({ lat: 43.2, lon: 76.9 })).toBe('dgis://2gis.ru/routeSearch/rsType/car/to/76.9,43.2')
  })
})

describe('outbox', () => {
  let disk: string | null
  let now: number
  let n: number
  let online: boolean
  let got: string[]
  let refuse: Record<string, string>
  let removed: string[]
  let photoError: ApiError | null
  let batchError: ApiError | null
  const refused: string[] = []

  const deps = (): OutboxDeps => ({
    load: async () => disk,
    save: async (v) => { disk = v },
    send: async (events): Promise<Answer[]> => {
      if (!online) throw new ApiError(0, 'network_error', 'нет связи')
      if (batchError) { const e = batchError; batchError = null; throw e }
      return events.map((e) => {
        if (!(e.kind in refuse)) got.push(e.id)
        return { id: e.id, accepted: !(e.kind in refuse), message: refuse[e.kind] }
      })
    },
    upload: async (_run, uri) => {
      if (!online) throw new ApiError(0, 'network_error', 'нет связи')
      if (photoError) throw photoError
      got.push(uri)
    },
    removeFile: (uri) => { removed.push(uri) },
    uuid: () => `e${++n}`,
    now: () => now,
  })
  const flush = (b: Outbox) => b.flush((m) => refused.push(...m))

  beforeEach(() => {
    disk = null; now = T; n = 0; online = true; got = []; refuse = {}; removed = []
    photoError = null; batchError = null; refused.length = 0
  })

  it('airplane mode: three steps and a photo survive a restart and arrive once, in order', async () => {
    online = false
    const a = new Outbox(deps())
    await a.press('t1', 'head')
    now += 60_000
    await a.press('t1', 'arrive', { photo: 'file' })
    now += 60_000
    await a.press('t1', 'depart', { came: ['a'] })
    now += 60_000
    expect(await flush(a)).toBe(false)

    const b = new Outbox(deps()) // приложение перезапустили
    online = true
    expect(await flush(b)).toBe(true)
    expect(got).toEqual(['e1', 'e2', 'file', 'e3'])
    expect(b.queue).toEqual([])
    expect(removed).toEqual(['file'])
    await flush(b)
    expect(got).toHaveLength(4)
  })

  it('keeps the time of the press, not of the sending', async () => {
    const b = new Outbox(deps())
    await b.press('t1', 'head')
    expect(b.queue[0].at).toBe(new Date(T).toISOString())
  })

  it('a press can be undone for 10 seconds and is not sent meanwhile', async () => {
    const b = new Outbox(deps())
    await b.press('t1', 'arrive', { photo: 'file' })
    now += 9_999
    await flush(b)
    expect(got).toEqual([])
    await b.undo()
    expect(b.queue).toEqual([])
    expect(removed).toEqual(['file'])
    await b.press('t1', 'head')
    now += 30_000
    await b.undo() // поздно
    await flush(b)
    expect(got).toEqual(['e2'])
  })

  it('"cannot continue" goes at once', async () => {
    const b = new Outbox(deps())
    await b.press('t1', 'stop', { reason: 'ДТП' })
    await flush(b)
    expect(got).toEqual(['e1'])
  })

  it('a refused press does not block the next ones', async () => {
    refuse = { arrive: 'Этот рейс передан другому водителю' }
    const b = new Outbox(deps())
    await b.press('t1', 'arrive', { photo: 'file' })
    await b.press('t2', 'head')
    now += 30_000
    await flush(b)
    expect(refused).toEqual(['Этот рейс передан другому водителю'])
    expect(removed).toEqual(['file'])
    expect(got).toEqual(['e2'])
  })

  it('server failure keeps everything, a broken photo does not lock the queue', async () => {
    const b = new Outbox(deps())
    await b.press('t1', 'arrive', { photo: 'file' })
    await b.press('t1', 'depart')
    now += 30_000
    photoError = new ApiError(500, 'x', 'сбой')
    await flush(b)
    expect(b.queue).toHaveLength(2)
    photoError = new ApiError(422, 'invalid_photo', 'не фото')
    await flush(b)
    expect(b.queue).toEqual([])
    expect(refused).toEqual(['не фото'])
    expect(got).toEqual(['e1', 'e2'])
  })

  it('a batch the server cannot read loses one press, not all', async () => {
    const b = new Outbox(deps())
    await b.press('t1', 'head')
    await b.press('t1', 'finish')
    now += 30_000
    batchError = new ApiError(422, 'validation_error', 'плохо')
    await flush(b)
    expect(got).toEqual(['e2'])
  })

  it('parallel flushes send once', async () => {
    const b = new Outbox(deps())
    await b.press('t1', 'head')
    now += 30_000
    await Promise.all([flush(b), flush(b), flush(b)])
    expect(got).toEqual(['e1'])
  })

  it('a press made while sending is not lost', async () => {
    const d = deps()
    const b = new Outbox(d)
    await b.press('t1', 'head')
    now += 30_000
    const send = d.send
    d.send = async (e, at) => { await b.press('t1', 'finish'); d.send = send; return send(e, at) }
    await flush(b)
    expect(b.queue.map((x) => x.kind)).toEqual(['finish'])
  })
})

describe('share text', () => {
  it('who, when, which car and the link', () => {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { shareText } = require('../features/shift/VenueTrips') as typeof import('../features/shift/VenueTrips')
    const text = shareText({
      trip_id: 't', label: 'Алма#1', meeting_at: '2026-12-01T18:10:00Z', step: null, driver_name: 'Ержан',
      car: 'Toyota Camry, белый, 123 ABC 02', people: ['Асель', 'Болат'], url: 'https://x/t/abc', car_lat: null, car_lon: null,
    })
    expect(text).toBe(
      'Развозка HomeWay, сбор в 23:10. Машина и водитель — по ссылке:\nАсель, Болат\nЕржан, Toyota Camry, белый, 123 ABC 02\nhttps://x/t/abc',
    )
  })
})

describe('archive', () => {
  it('last 30 shifts and nights newest first', () => {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { byNight, period } = require('../features/archive/api') as typeof import('../features/archive/api')
    expect(period(new Date('2026-12-05T02:00:00Z'))).toEqual({ from: '2026-11-05', to: '2026-12-04' })
    const t = (d: string, id: string) => ({ shift_date: d, run_id: id }) as never
    expect(byNight([t('2026-12-01', 'a'), t('2026-12-03', 'b'), t('2026-12-01', 'c')]).map((n) => [n.date, n.trips.length]))
      .toEqual([['2026-12-03', 1], ['2026-12-01', 2]])
  })
})

describe('archive periods', () => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const P = require('../features/archive/periods') as typeof import('../features/archive/periods')

  it('day, week from Monday, month', () => {
    expect(P.periodOf('day', '2026-12-04')).toEqual({ from: '2026-12-04', to: '2026-12-04' })
    expect(P.periodOf('week', '2026-12-04')).toEqual({ from: '2026-11-30', to: '2026-12-06' }) // пятница
    expect(P.periodOf('week', '2026-11-30')).toEqual({ from: '2026-11-30', to: '2026-12-06' }) // понедельник
    expect(P.periodOf('week', '2026-12-06')).toEqual({ from: '2026-11-30', to: '2026-12-06' }) // воскресенье
    expect(P.periodOf('month', '2026-02-14')).toEqual({ from: '2026-02-01', to: '2026-02-28' })
    expect(P.periodOf('month', '2028-02-14').to).toBe('2028-02-29')
  })

  it('arrows go to the neighbour period, across years', () => {
    expect(P.shift('month', P.periodOf('month', '2026-01-10'), -1)).toEqual({ from: '2025-12-01', to: '2025-12-31' })
    expect(P.shift('week', P.periodOf('week', '2026-12-04'), 1)).toEqual({ from: '2026-12-07', to: '2026-12-13' })
    expect(P.shift('day', P.periodOf('day', '2026-03-01'), -1)).toEqual({ from: '2026-02-28', to: '2026-02-28' })
  })

  it('titles', () => {
    expect(P.title('month', P.periodOf('month', '2026-12-04'))).toBe('Декабрь 2026')
    expect(P.title('week', P.periodOf('week', '2026-12-04'))).toBe('30 ноября – 6 декабря')
    expect(P.title('week', P.periodOf('week', '2026-12-09'))).toBe('7–13 декабря')
    expect(P.title('day', P.periodOf('day', '2026-12-04'))).toBe('4 декабря')
  })

  it('totals for the salary', () => {
    const trip = (step: string | null, came: boolean[], m: number | null) =>
      ({ step, distance_m: m, people: came.map((c, i) => ({ item_id: String(i), full_name: '', came: c })) }) as never
    expect(P.totals([trip('done', [true, true, false], 10_800), trip('cancelled', [false], null), trip(null, [], 3_650)]))
      .toEqual({ trips: 3, done: 1, cancelled: 1, people: 2, km: 14.5 })
  })

  it('"show more" pages of 30 shifts back from today', () => {
    expect(P.page('2026-12-04', 0)).toEqual({ from: '2026-11-05', to: '2026-12-04' })
    expect(P.page('2026-12-04', 1)).toEqual({ from: '2026-10-06', to: '2026-11-04' })
  })
})

describe('update banner', () => {
  it('offers a newer build only', () => {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { needsUpdate } = require('../features/update/UpdateBanner') as typeof import('../features/update/UpdateBanner')
    const latest = { android_version_code: 3, android_apk_url: 'https://x/homeway-3.apk' }
    expect(needsUpdate('2', latest)).toBe(true)
    expect(needsUpdate('3', latest)).toBe(false)
    expect(needsUpdate(null, latest)).toBe(false) // Expo Go
    expect(needsUpdate('2', { ...latest, android_apk_url: '' })).toBe(false)
  })
})

describe('gps', () => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const G = require('../features/gps/logic') as typeof import('../features/gps/logic')
  const fix = (s: number, lat = 43.25, lon = 76.92) => ({
    at: new Date(Date.UTC(2026, 11, 4, 18, 0, s)).toISOString(), lat, lon, accuracy_m: 5, speed_ms: null,
  })

  it('records the whole shift: from the first "on my way" to the end of the last trip', () => {
    const t = (step: string | null) => ({ step })
    expect(G.shouldTrack([t(null), t(null)])).toBe(false) // смена не начата
    expect(G.shouldTrack([t('heading'), t(null)])).toBe(true)
    expect(G.shouldTrack([t('done'), t(null)])).toBe(true) // между рейсами — тоже
    expect(G.shouldTrack([t('cancelled'), t('waiting')])).toBe(true)
    expect(G.shouldTrack([t('done'), t('cancelled')])).toBe(false) // смена окончена
    expect(G.shouldTrack([])).toBe(false)
  })

  it('every 10 s when moving, once a minute when parked', () => {
    const moving = Array.from({ length: 7 }, (_, i) => fix(i * 5, 43.25 + i * 0.001))
    expect(G.keep(moving, null).map((f) => f.at.slice(17, 19))).toEqual(['00', '10', '20', '30'])
    const parked = Array.from({ length: 13 }, (_, i) => fix(i * 10))
    expect(G.keep(parked, null).map((f) => f.at.slice(14, 19))).toEqual(['00:00', '01:00', '02:00'])
    expect(G.keep([fix(70)], fix(0))).toHaveLength(1) // минута на месте — точка
    expect(G.keep([fix(5)], fix(0))).toHaveLength(0)
    expect(Math.round(G.metres({ lat: 43.25, lon: 76.92 }, { lat: 43.26, lon: 76.92 }))).toBe(1112)
  })

  it('battery tips by phone brand, general for unknown', () => {
    expect(G.batteryTips('Xiaomi')[0]).toContain('Контроль активности')
    expect(G.batteryTips('samsung')[1]).toContain('Спящих приложений')
    expect(G.batteryTips('HONOR')[0]).toContain('Запуск приложений')
    expect(G.batteryTips('realme')[0]).toContain('фоновую работу')
    expect(G.batteryTips('TECNO')[0]).toContain('Phone Master')
    expect(G.batteryTips('nokia')).toEqual(G.batteryTips(null))
  })
})

describe('auto drop-off in the queue view', () => {
  it('a dropped passenger keeps its time and the step stays "driving" until the server closes the trip', () => {
    const t = { ...trip('t1', 'driving'), stops: [{ ...stop('a'), came: true, dropped_at: '2026-12-01T18:40:00Z', drop_source: 'gps' as const }] }
    const [out] = withQueue([t], [])
    expect(out.step).toBe('driving')
    expect(out.stops[0].dropped_at).toBe('2026-12-01T18:40:00Z')
  })
})

describe('full route in 2GIS', () => {
  const home = (id: string, lon: number, more = {}) => ({ ...stop(id), point: { lat: 43.25, lon }, ...more })
  const base = {
    ...trip('t1', 'waiting'),
    pickup: { lat: 43.2, lon: 76.9 },
    stops: [home('a', 76.91), home('b', 76.92, { came: false }), home('c', 76.93)],
  }
  const next = { ...trip('t2'), pickup: { lat: 43.3, lon: 76.8 } }
  const P = 'https://2gis.kz/almaty/directions/points/'

  it('at the venue: venue → homes in drop order → next venue; "did not come" skipped', () => {
    expect(toDrop(base).map((s) => s.item_id)).toEqual(['a', 'c'])
    expect(routeLink(base, next)).toBe(`${P}76.9%2C43.2%7C76.91%2C43.25%7C76.93%2C43.25%7C76.8%2C43.3`)
    expect(routeLink(base, null)).toBe(`${P}76.9%2C43.2%7C76.91%2C43.25%7C76.93%2C43.25`)
  })

  it('"Выезжаем" opens the route through the homes of those marked as came', () => {
    const fresh = { ...base, stops: [home('a', 76.91), home('b', 76.92), home('c', 76.93)] }
    expect(departLink(fresh, ['a', 'c'], null)).toBe(`${P}76.9%2C43.2%7C76.91%2C43.25%7C76.93%2C43.25`)
  })

  it('on the way: from where the driver is, only those still in the car', () => {
    const driving = { ...base, step: 'driving' as const, stops: [home('a', 76.91, { dropped_at: 'x' }), home('c', 76.93)] }
    expect(routeLink(driving, null)).toBe(`${P}%7C76.93%2C43.25`)
  })
})
