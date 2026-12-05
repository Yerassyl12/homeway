import type { Point } from '../../api/geo'

export type Step = 'heading' | 'waiting' | 'driving' | 'done' | 'cancelled'
export type Kind = 'head' | 'arrive' | 'depart' | 'nobody' | 'finish' | 'stop'

export interface Stop {
  item_id: string
  full_name: string
  phone: string | null
  point: Point
  note: string | null
  eta: string
  came: boolean | null
  dropped_at?: string | null
  drop_source?: 'gps' | 'driver' | 'admin' | 'unconfirmed' | null
}

export interface Trip {
  run_id: string
  label: string
  venue_name: string
  pickup: Point
  pickup_note: string | null
  arrive_at: string
  meeting_at: string
  wait_until: string
  end_at: string
  step: Step | null
  has_photo: boolean
  by_admin: boolean
  stopped: boolean
  stops: Stop[]
}

export interface Shift {
  shift_date: string
  trips_count: number | null
  published: boolean
  version: number | null
  plan_id: string | null
  needs_ack: boolean
  changes: string[]
  trips: Trip[]
}

/** Нажатие, которое ещё не на сервере. */
export interface Press {
  id: string
  run_id: string
  kind: Kind
  at: string
  /** До этого момента нажатие можно отменить, и оно не отправляется. */
  send_after: string
  came: string[]
  reason: string | null
  /** Фото на точке (файл в телефоне) — уходит сразу после своего нажатия. */
  photo: string | null
  /** Само нажатие сервер уже принял, осталось фото. */
  sent?: boolean
}

export interface Contact {
  phone: string
  placeholder: boolean
}
