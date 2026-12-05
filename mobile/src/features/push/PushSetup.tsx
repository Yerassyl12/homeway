import * as Notifications from 'expo-notifications'
import { useRouter } from 'expo-router'
import { useEffect } from 'react'
import { useSession } from '../auth/session'
import { screenFor } from './logic'
import { registerPush } from './register'

/** Вошли — включить уведомления; нажали на уведомление — открыть нужный экран. */
export function PushSetup() {
  const { status, user } = useSession()
  const router = useRouter()
  const last = Notifications.useLastNotificationResponse()
  const ready = status === 'authenticated' && user != null && !user.must_change_password

  useEffect(() => {
    if (ready) registerPush().catch(() => undefined) // без сети — попробуем при следующем запуске
  }, [ready, user?.id])

  useEffect(() => {
    if (!ready || !last) return
    const route = screenFor(user?.role, last.notification.request.content.data)
    if (route) router.push(route)
    void Notifications.clearLastNotificationResponseAsync()
  }, [ready, last, user?.role, router])

  return null
}
