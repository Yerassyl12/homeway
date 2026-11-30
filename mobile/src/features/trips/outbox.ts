/**
 * Очередь нажатий водителя. Живёт в телефоне и переживает перезапуск приложения: нажатие удаляется,
 * только когда сервер на него ответил. Отправка — по одной за раз и строго по порядку.
 */
import { ApiError } from '../../api/client'
import { afterAnswer, nextBatch, undoable, UNDO_MS, type Answer } from './logic'
import type { Kind, Press } from './types'

export interface OutboxDeps {
  load: () => Promise<string | null>
  save: (value: string) => Promise<void>
  send: (events: Press[], sentAt: string) => Promise<Answer[]>
  upload: (runId: string, uri: string) => Promise<void>
  removeFile: (uri: string) => void
  uuid: () => string
  now: () => number
}

/** Эту ошибку повтор не исправит. Нет связи, 401, 429 и 5xx — исправит. */
const isFinal = (e: unknown) =>
  e instanceof ApiError && e.status >= 400 && e.status < 500 && ![401, 403, 408, 429].includes(e.status)

export class Outbox {
  queue: Press[] = []
  private ready: Promise<void>
  private flushing: Promise<boolean> | null = null
  private listeners = new Set<() => void>()

  constructor(private deps: OutboxDeps) {
    this.ready = deps.load().then((raw) => {
      this.queue = raw ? (JSON.parse(raw) as Press[]) : []
      this.changed()
    })
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  private changed() {
    for (const l of this.listeners) l()
  }

  private async set(queue: Press[]) {
    this.queue = queue
    this.changed()
    await this.deps.save(JSON.stringify(queue))
  }

  async press(
    run_id: string,
    kind: Kind,
    extra: { came?: string[]; reason?: string; photo?: string } = {},
  ): Promise<void> {
    await this.ready
    const now = this.deps.now()
    // «Не могу продолжать» — срочно: без 10 секунд на раздумье.
    const wait = kind === 'stop' ? 0 : UNDO_MS
    await this.set([
      ...this.queue,
      {
        id: this.deps.uuid(),
        run_id,
        kind,
        at: new Date(now).toISOString(),
        send_after: new Date(now + wait).toISOString(),
        came: extra.came ?? [],
        reason: extra.reason ?? null,
        photo: extra.photo ?? null,
      },
    ])
  }

  async undo(): Promise<void> {
    await this.ready
    const last = undoable(this.queue, this.deps.now())
    if (!last) return
    await this.set(this.queue.filter((p) => p.id !== last.id))
    if (last.photo) this.deps.removeFile(last.photo)
  }

  /** Отправить, что пора. true — сервер что-то получил (надо обновить рейсы). */
  flush(onRefused: (messages: string[]) => void): Promise<boolean> {
    this.flushing ??= this.run(onRefused).finally(() => {
      this.flushing = null
    })
    return this.flushing
  }

  private async run(onRefused: (messages: string[]) => void): Promise<boolean> {
    await this.ready
    let progress = false
    for (;;) {
      const { events, photo } = nextBatch(this.queue, this.deps.now())
      if (events.length === 0 && !photo) return progress
      try {
        if (events.length > 0) {
          const part = events.slice(0, 50)
          const answers = await this.deps.send(part, new Date(this.deps.now()).toISOString())
          // Сервер промолчал о нажатии — не теряем его и не зацикливаемся.
          const known = answers.filter((a) => part.some((p) => p.id === a.id))
          const result = afterAnswer(this.queue, known)
          await this.set(result.queue)
          for (const p of result.dropped) if (p.photo) this.deps.removeFile(p.photo)
          if (result.refused.length) onRefused(result.refused)
          if (known.length > 0) progress = true
          if (known.length < part.length) return progress
          if (events.length > part.length) continue
        }
        const waiting = photo && this.queue.find((p) => p.id === photo.id)
        if (waiting?.photo) {
          await this.upload(waiting, waiting.photo, onRefused)
          progress = true
        }
      } catch (e) {
        if (!isFinal(e)) return progress
        // Сервер не понял саму пачку: пробуем по одному, чтобы одно нажатие не заперло остальные.
        const first = events[0]
        if (!first) return progress
        await this.set(this.queue.filter((p) => p.id !== first.id))
        if (first.photo) this.deps.removeFile(first.photo)
        onRefused([(e as ApiError).message])
      }
    }
  }

  private async upload(p: Press, uri: string, onRefused: (messages: string[]) => void) {
    try {
      await this.deps.upload(p.run_id, uri)
    } catch (e) {
      if (!isFinal(e)) throw e
      onRefused([(e as ApiError).message])
    }
    await this.set(this.queue.filter((x) => x.id !== p.id))
    this.deps.removeFile(uri)
  }
}
