import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ApiError, API_BASE } from '../../api/client'
import { prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import { time } from '../plan/time'
import { MapView } from '../../components/MapView'

export interface PublicTrip {
  status: 'planned' | 'heading' | 'waiting' | 'driving' | 'done' | 'cancelled' | 'removed'
  venue_name?: string | null
  pickup_note?: string | null
  meeting_at?: string | null
  arrive_at?: string | null
  people: string[]
  driver_name?: string | null
  driver_phone?: string | null
  plate?: string | null
  car?: string | null
  color?: string | null
  has_car_photo: boolean
  has_photo: boolean
  car_lat?: number | null
  car_lon?: number | null
  car_seen_s?: number | null
  eta_min?: number | null
}

const s = t.staff
const OVER = ['done', 'cancelled', 'removed'] as const
type Over = (typeof OVER)[number]
type Live = Exclude<PublicTrip['status'], Over>

/** Фото по ссылке: без входа. Нет фото — блока нет. */
function Photo({ src, alt }: { src: string; alt: string }) {
  const [failed, setFailed] = useState(false)
  return failed ? null : (
    <img className="staff-photo" src={src} alt={alt} onError={() => setFailed(true)} />
  )
}

async function load(token: string): Promise<PublicTrip | null> {
  const response = await fetch(`${API_BASE}/public/trips/${encodeURIComponent(token)}`)
  if (response.status === 404) return null
  if (!response.ok) throw new ApiError(response.status, 'http_error', t.common.error)
  return (await response.json()) as PublicTrip
}

/** Страница для персонала: к какой машине выйти и когда. Без входа, по ссылке из WhatsApp. */
export function StaffPage({ token }: { token: string }) {
  const trip = useQuery({
    queryKey: ['public-trip', token],
    queryFn: () => load(token),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  })
  const d = trip.data
  const base = `${API_BASE}/public/trips/${encodeURIComponent(token)}`
  const over = d && (OVER as readonly string[]).includes(d.status)

  return (
    <main className="staff">
      <p className="staff-brand">{t.appName}</p>
      {trip.isPending && <p className="muted">{t.common.loading}</p>}
      {trip.isError && <p className="error">{s.error}</p>}
      {trip.data === null && <h1>{s.gone}</h1>}
      {d && over && <h1>{s.over[d.status as Over]}</h1>}
      {d && !over && d.meeting_at && (
        <>
          <section className={`staff-status staff-${d.status}`} aria-live="polite">
            <h1>{s.status[d.status as Live]}</h1>
            {d.status === 'heading' && d.eta_min != null && (
              <p className="staff-big">{s.eta(d.eta_min)}</p>
            )}
            {d.status === 'heading' && d.eta_min == null && d.arrive_at && (
              <p>{s.arriveBy(time(d.arrive_at))}</p>
            )}
          </section>
          {d.car_lat != null && d.car_lon != null && (
            <section className="staff-map" aria-label={s.map}>
              <MapView
                height={260}
                markers={[
                  { id: 'car', point: { lat: d.car_lat, lon: d.car_lon }, label: d.plate ?? s.car, color: '#1f6feb' },
                ]}
              />
            </section>
          )}
          <section className="staff-card">
            <p className="muted">{d.venue_name}</p>
            <p className="staff-big">{s.meeting(time(d.meeting_at))}</p>
            {d.pickup_note && <p>{d.pickup_note}</p>}
          </section>
          {d.status === 'waiting' && d.has_photo && (
            <Photo src={`${base}/spot?v=${d.status}`} alt={s.spotPhoto} />
          )}
          {d.driver_name ? (
            <section className="staff-card">
              {d.plate && <p className="staff-plate">{d.plate}</p>}
              {d.car && (
                <p className="staff-big">
                  {d.car}, {d.color}
                </p>
              )}
              {d.has_car_photo && <Photo src={`${base}/car`} alt={s.carPhoto} />}
              <p>
                {s.driver}: <strong>{d.driver_name}</strong>
              </p>
              {d.driver_phone && (
                <a className="btn btn-primary staff-call" href={`tel:${d.driver_phone}`}>
                  {s.call(prettyPhone(d.driver_phone))}
                </a>
              )}
            </section>
          ) : (
            <p className="warn">{s.noDriver}</p>
          )}
          <section className="staff-card">
            <p className="muted">{s.together}</p>
            <ul>
              {d.people.map((name, i) => (
                <li key={i}>{name}</li>
              ))}
            </ul>
          </section>
          <p className="muted small">{s.auto}</p>
        </>
      )}
    </main>
  )
}
