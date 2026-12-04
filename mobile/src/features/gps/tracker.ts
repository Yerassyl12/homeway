/** Включить и выключить запись GPS на смену; проверить разрешения. */
import * as Location from 'expo-location'
import * as TaskManager from 'expo-task-manager'
import { Platform } from 'react-native'
import { t } from '../../strings'
import { MOVING_MS } from './logic'
import { clear, flush } from './store'
import { GPS_TASK } from './task'

export type Access = 'ok' | 'need-location' | 'need-always' | 'gps-off' | 'unsupported'

/** Можно ли начинать смену: GPS включён и разрешён «всегда». */
export async function access(): Promise<Access> {
  if (!(await TaskManager.isAvailableAsync())) return 'unsupported' // Expo Go — только своя сборка
  if (!(await Location.hasServicesEnabledAsync())) return 'gps-off'
  if ((await Location.getForegroundPermissionsAsync()).status !== 'granted') return 'need-location'
  if ((await Location.getBackgroundPermissionsAsync()).status !== 'granted') return 'need-always'
  return 'ok'
}

/** Спросить разрешения по шагам: сначала «во время использования», потом «всегда». */
export async function ask(): Promise<Access> {
  const fg = await Location.requestForegroundPermissionsAsync()
  if (fg.status !== 'granted') return access()
  await Location.requestBackgroundPermissionsAsync()
  return access()
}

export async function running(): Promise<boolean> {
  return (
    (await TaskManager.isAvailableAsync()) &&
    (await Location.hasStartedLocationUpdatesAsync(GPS_TASK).catch(() => false))
  )
}

export async function start(): Promise<void> {
  if (await running()) return
  await Location.startLocationUpdatesAsync(GPS_TASK, {
    accuracy: Location.Accuracy.BestForNavigation,
    timeInterval: MOVING_MS,
    distanceInterval: 0,
    // Android без уведомления останавливает фоновую работу; на iPhone — синяя полоска сверху.
    foregroundService: {
      notificationTitle: t.gps.serviceTitle,
      notificationBody: t.gps.serviceBody,
      killServiceOnDestroy: false,
    },
    showsBackgroundLocationIndicator: true,
    pausesUpdatesAutomatically: false,
    activityType: Location.ActivityType.AutomotiveNavigation,
  })
}

/** Смена закончилась: остановить и отправить остаток. */
export async function stop(): Promise<void> {
  if (await running()) await Location.stopLocationUpdatesAsync(GPS_TASK)
  await flush().catch(() => undefined)
}

/** Выход из аккаунта: чужие точки не уходят под другим водителем. */
export async function forget(): Promise<void> {
  if (await running()) await Location.stopLocationUpdatesAsync(GPS_TASK)
  await clear()
}

export const isAndroid = Platform.OS === 'android'
