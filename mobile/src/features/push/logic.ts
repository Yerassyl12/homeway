/** Чистая логика уведомлений (без телефона — легко проверить тестами). */

export type PushRoute = '/driver/plan' | '/venue/shift'

/** Какой экран открыть по нажатию. Сервер присылает screen: plan | shift. */
export function screenFor(role: string | undefined, data: unknown): PushRoute | null {
  const screen = (data as { screen?: unknown } | null)?.screen
  if (role === 'driver' && screen === 'plan') return '/driver/plan'
  if (role === 'venue_admin' && screen === 'shift') return '/venue/shift'
  return null
}
