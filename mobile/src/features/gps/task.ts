/**
 * Фоновая задача GPS. Объявляется при запуске приложения (TaskManager требует это на верхнем
 * уровне модуля): система вызывает её с точками, даже когда открыт 2GIS и погашен экран.
 */
import type { LocationObject } from 'expo-location'
import * as TaskManager from 'expo-task-manager'
import type { Fix } from './logic'
import { add, flush } from './store'

export const GPS_TASK = 'homeway-gps'
const SEND_EVERY_MS = 30_000
let lastSent = 0

export const toFix = (l: LocationObject): Fix => ({
  at: new Date(l.timestamp).toISOString(),
  lat: l.coords.latitude,
  lon: l.coords.longitude,
  accuracy_m: l.coords.accuracy ?? null,
  speed_ms: l.coords.speed !== null && l.coords.speed >= 0 ? l.coords.speed : null,
})

TaskManager.defineTask<{ locations: LocationObject[] }>(GPS_TASK, async ({ data, error }) => {
  if (error || !data?.locations?.length) return
  await add(data.locations.map(toFix))
  if (Date.now() - lastSent >= SEND_EVERY_MS) {
    lastSent = Date.now()
    await flush().catch(() => undefined) // нет связи — уйдёт со следующей пачкой
  }
})
