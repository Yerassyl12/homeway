import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { AppState } from 'react-native'
import { ApiError } from '../../api/client'
import { t } from '../../strings'
import { ackPlan, getContact, myShift } from './api'
import { lostPhoto, outboxOf, saved } from './device'
import { shouldTrack } from '../gps/logic'
import { flush as flushGps } from '../gps/store'
import { running, start as startGps, stop as stopGps } from '../gps/tracker'
import { currentShift, sameShift, withQueue } from './logic'
import type { Contact, Shift } from './types'

const POLL_MS = 30_000
const FLUSH_MS = 2_000

export function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
}

/** Рейсы водителя: с сервера, а без связи — сохранённые, плюс ещё не отправленные нажатия. */
export function useDriverShift(userId: string) {
  const box = useMemo(() => outboxOf(userId), [userId])
  const queue = useSyncExternalStore(
    useCallback((cb: () => void) => box.subscribe(cb), [box]),
    () => box.queue,
  )
  const [shift, setShift] = useState<Shift | null>(null)
  const [contact, setContact] = useState<Contact | null>(null)
  const [offline, setOffline] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notices, setNotices] = useState<string[]>([])
  const loading = useRef(false)

  const load = useCallback(async () => {
    if (loading.current) return
    loading.current = true
    const date = currentShift(new Date())
    try {
      const fresh = await myShift(date)
      setShift(fresh)
      setOffline(false)
      setError(null)
      await saved.setShift(userId, fresh)
      const c = await getContact()
      setContact(c)
      await saved.setContact(c)
    } catch (e) {
      const network = e instanceof ApiError && e.code === 'network_error'
      setOffline(network)
      setError(network ? null : e instanceof ApiError ? e.message : t.common.error)
    } finally {
      loading.current = false
    }
  }, [userId])

  const flush = useCallback(async () => {
    const sent = await box.flush((messages) => setNotices((n) => [...n, ...messages]))
    if (sent) await load()
  }, [box, load])

  useEffect(() => {
    let cancelled = false
    void saved.shift(userId).then((s) => {
      const usable = sameShift(s, currentShift(new Date()))
      if (!cancelled && usable) setShift((now) => now ?? usable)
    })
    void saved.contact().then((c) => !cancelled && c && setContact((now) => now ?? c))
    void lostPhoto(userId).then(
      (photo) => photo && box.press(photo.runId, 'arrive', { photo: photo.uri }),
    )
    const first = setTimeout(() => void load(), 0)
    const poll = setInterval(() => void load(), POLL_MS)
    const send = setInterval(() => void flush(), FLUSH_MS)
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') void flush().then(load)
    })
    return () => {
      cancelled = true
      clearTimeout(first)
      clearInterval(poll)
      clearInterval(send)
      sub.remove()
    }
  }, [userId, box, load, flush])

  // Первый раз план увиден — подтверждать нечего, просто сообщаем серверу, что он открыт.
  const planId = shift?.plan_id ?? null
  const firstSeen = shift !== null && shift.needs_ack && shift.changes.length === 0 && !offline
  const date = shift?.shift_date ?? null
  const confirm = useCallback(async () => {
    if (!planId || !date) return
    try {
      await ackPlan(date, planId)
    } catch {
      // План снова изменился или нет связи — новая загрузка покажет, что подтверждать.
    }
    await load()
  }, [planId, date, load])
  useEffect(() => {
    if (!firstSeen || !planId || !date) return
    const timer = setTimeout(() => void ackPlan(date, planId).catch(() => undefined), 0)
    return () => clearTimeout(timer)
  }, [firstSeen, planId, date])

  const trips = useMemo(() => withQueue(shift?.trips ?? [], queue), [shift, queue])

  // Запись GPS идёт всю смену: от первого «Еду на точку» до конца последнего рейса.
  const track = shouldTrack(trips)
  useEffect(() => {
    if (!shift?.published) return
    void (async () => {
      const on = await running()
      if (track && !on) await startGps().catch(() => undefined) // перезапуск телефона посреди смены
      if (!track && on) await stopGps()
    })()
  }, [track, shift?.published])
  useEffect(() => {
    const timer = setInterval(() => void flushGps().catch(() => undefined), 30_000)
    return () => clearInterval(timer)
  }, [])
  return {
    shift,
    trips,
    queue,
    box,
    contact,
    offline,
    error,
    notices,
    clearNotices: () => setNotices([]),
    confirm,
    reload: load,
  }
}
