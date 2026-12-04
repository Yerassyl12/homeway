/** Очередь точек GPS в телефоне. Переживает перезапуск; без связи копится и уходит потом. */
import Storage from 'expo-sqlite/kv-store'
import { api } from '../../api/client'
import { keep, MAX_QUEUE, type Fix } from './logic'

const QUEUE = 'gps:queue'
const LAST = 'gps:last'
const BATCH = 500

let busy: Promise<void> = Promise.resolve()

/** Все изменения очереди — по одному: фоновая задача и экран могут писать одновременно. */
function serial<T>(job: () => Promise<T>): Promise<T> {
  const next = busy.then(job, job)
  busy = next.then(
    () => undefined,
    () => undefined,
  )
  return next
}

async function read<T>(key: string, empty: T): Promise<T> {
  const raw = await Storage.getItem(key)
  return raw ? (JSON.parse(raw) as T) : empty
}

export function add(fixes: Fix[]): Promise<number> {
  return serial(async () => {
    const last = await read<Fix | null>(LAST, null)
    const fresh = keep(fixes, last)
    if (fresh.length === 0) return 0
    const queue = [...(await read<Fix[]>(QUEUE, [])), ...fresh].slice(-MAX_QUEUE)
    await Storage.setItem(QUEUE, JSON.stringify(queue))
    await Storage.setItem(LAST, JSON.stringify(fresh.at(-1)))
    return fresh.length
  })
}

export const pending = () => read<Fix[]>(QUEUE, []).then((q) => q.length)

/** Отправить накопленное. Сервер сам отбросит точки вне смены — их хранить не нужно. */
export function flush(): Promise<void> {
  return serial(async () => {
    for (;;) {
      const queue = await read<Fix[]>(QUEUE, [])
      if (queue.length === 0) return
      const part = queue.slice(0, BATCH)
      await api('/me/gps', {
        method: 'POST',
        body: { sent_at: new Date().toISOString(), points: part },
      })
      const rest = (await read<Fix[]>(QUEUE, [])).slice(part.length)
      await Storage.setItem(QUEUE, JSON.stringify(rest))
    }
  })
}

export function clear(): Promise<void> {
  return serial(async () => {
    await Storage.removeItem(QUEUE)
    await Storage.removeItem(LAST)
  })
}
