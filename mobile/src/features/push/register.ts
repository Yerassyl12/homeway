/**
 * Уведомления: разрешение, адрес телефона в Google (Firebase), канал Android.
 * На iPhone тот же код — адрес придёт от Apple, когда будет аккаунт.
 */
import * as Notifications from 'expo-notifications'
import { Platform } from 'react-native'
import { api } from '../../api/client'
import Storage from 'expo-sqlite/kv-store'

const SAVED = 'push.token'
export const CHANNEL = 'homeway'

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
})

/** После входа: спросить разрешение и сообщить серверу адрес телефона. */
export async function registerPush(): Promise<void> {
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync(CHANNEL, {
      name: 'Рейсы и план',
      importance: 6, // = Notifications.AndroidImportance.HIGH (линтер не видит перечисление)
    })
  }
  const { granted } = await Notifications.requestPermissionsAsync()
  if (!granted) return
  const { data: token } = await Notifications.getDevicePushTokenAsync()
  if (typeof token !== 'string') return
  await api<void>('/me/push-token', {
    method: 'PUT',
    body: { token, platform: Platform.OS === 'ios' ? 'ios' : 'android' },
  })
  await Storage.setItem(SAVED, token)
}

/** Перед выходом: этот телефон больше не получает уведомления этого человека. */
export async function unregisterPush(): Promise<void> {
  const token = await Storage.getItem(SAVED)
  if (!token) return
  await api<void>('/me/push-token/remove', {
    method: 'POST',
    body: { token, platform: Platform.OS === 'ios' ? 'ios' : 'android' },
  })
  await Storage.removeItem(SAVED)
}
