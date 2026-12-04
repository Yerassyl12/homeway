/** GPS водителя: когда писать, что отправлять, что подсказать про батарею. Чистые функции. */

export interface Fix {
  at: string
  lat: number
  lon: number
  accuracy_m: number | null
  speed_ms: number | null
}

export const MOVING_MS = 10_000 // решение: раз в 10 секунд в движении
export const PARKED_MS = 60_000 // на стоянке — раз в минуту
const PARKED_M = 25 // сдвинулся меньше — стоит
export const MAX_QUEUE = 20_000 // около двух смен без связи; старое не теряем, лишнее — с конца

/** Смена идёт: есть рейс в работе, или начатые рейсы закончены, но впереди ещё есть. */
export function shouldTrack(trips: { step: string | null }[]): boolean {
  const active = trips.some((t) => t.step === 'heading' || t.step === 'waiting' || t.step === 'driving')
  const started = trips.some((t) => t.step !== null)
  const ahead = trips.some((t) => t.step === null)
  return active || (started && ahead)
}

export function metres(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const r = 6_371_000
  const rad = Math.PI / 180
  const dLat = (b.lat - a.lat) * rad
  const dLon = (b.lon - a.lon) * rad
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2
  return 2 * r * Math.asin(Math.sqrt(h))
}

/** Какие точки сохранить: в движении — не чаще раза в 10 с, на стоянке — раз в минуту. */
export function keep(fixes: Fix[], last: Fix | null): Fix[] {
  const out: Fix[] = []
  let prev = last
  for (const f of [...fixes].sort((x, y) => x.at.localeCompare(y.at))) {
    if (prev) {
      const gap = Date.parse(f.at) - Date.parse(prev.at)
      const moved = metres(prev, f) >= PARKED_M
      if (gap < MOVING_MS || (!moved && gap < PARKED_MS)) continue
    }
    out.push(f)
    prev = f
  }
  return out
}

/** Подсказка, как не дать телефону выключить GPS: у каждой марки своё меню. */
export function batteryTips(brand: string | null): string[] {
  const b = (brand ?? '').toLowerCase()
  const common = [
    'Настройки → Приложения → HomeWay → Батарея → «Без ограничений».',
    'Не закрывайте HomeWay смахиванием во время смены — сворачивать можно.',
  ]
  if (b.includes('samsung')) {
    return [
      'Настройки → Приложения → HomeWay → Батарея → «Без ограничений».',
      'Настройки → Обслуживание устройства → Батарея → Ограничения в фоновом режиме → уберите HomeWay из «Спящих приложений».',
      common[1],
    ]
  }
  if (['xiaomi', 'redmi', 'poco'].some((x) => b.includes(x))) {
    return [
      'Настройки → Приложения → HomeWay → Контроль активности → «Нет ограничений».',
      'Там же включите «Автозапуск».',
      'В списке открытых приложений потяните HomeWay вниз и нажмите замок.',
      common[1],
    ]
  }
  if (['huawei', 'honor'].some((x) => b.includes(x))) {
    return [
      'Настройки → Батарея → Запуск приложений → HomeWay → выключите «Автоматически» и включите все три переключателя.',
      common[1],
    ]
  }
  if (['oppo', 'realme', 'oneplus'].some((x) => b.includes(x))) {
    return [
      'Настройки → Батарея → HomeWay → «Разрешить фоновую работу».',
      'Настройки → Приложения → HomeWay → Использование батареи → разрешите работу в фоне и автозапуск.',
      common[1],
    ]
  }
  if (b.includes('vivo') || b.includes('iqoo')) {
    return [
      'Настройки → Батарея → Высокое энергопотребление в фоне → включите HomeWay.',
      'i Manager → Приложения → Автозапуск → включите HomeWay.',
      common[1],
    ]
  }
  if (['tecno', 'infinix', 'itel'].some((x) => b.includes(x))) {
    return [
      'Phone Master → Автозапуск → включите HomeWay.',
      'Настройки → Батарея → Оптимизация → HomeWay → «Не оптимизировать».',
      common[1],
    ]
  }
  return common
}
