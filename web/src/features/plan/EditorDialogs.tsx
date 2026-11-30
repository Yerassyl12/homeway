import { useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { t } from '../../strings'
import { candidates, type Change, type Draft, type DraftTrip } from './draftApi'
import { shiftMoment, time, tripName } from './time'

const e = t.editor

export function Dialog({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={title}>
      <div className="card modal modal-wide">
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  )
}

interface Props {
  draft: Draft
  busy: boolean
  error: string | null
  onChange: (change: Change) => void
  onClose: () => void
}

function Failure({ error }: { error: string | null }) {
  return error ? (
    <p className="error" role="alert">
      {error}
    </p>
  ) : null
}

function Close({ onClose }: { onClose: () => void }) {
  return (
    <div className="modal-actions">
      <button type="button" className="btn" onClick={onClose}>
        {t.drivers.close}
      </button>
    </div>
  )
}

/** Кому отдать рейс: водители с причинами, обмен с другим рейсом, «без водителя». */
export function GiveDialog({ draft, busy, error, onChange, onClose, trip }: Props & { trip: DraftTrip }) {
  const [q, setQ] = useState('')
  const [other, setOther] = useState('')
  const list = useQuery({
    queryKey: ['candidates', draft.id, draft.revision, trip.id],
    queryFn: () => candidates(draft, trip.id),
    retry: false,
  })
  const names = new Map(draft.drivers.map((d) => [d.driver_id, d.full_name]))
  const swappable = draft.trips.filter(
    (x) => x.state !== 'finished' && x.driver_id && x.driver_id !== trip.driver_id,
  )
  const found = (list.data ?? []).filter((c) =>
    c.full_name.toLowerCase().includes(q.trim().toLowerCase()),
  )
  return (
    <Dialog title={e.giveTitle(tripName(trip))}>
      <p className="muted">
        {e.now}: {trip.driver_id ? names.get(trip.driver_id) : e.noDriver}
      </p>
      <Failure error={error} />
      {trip.driver_id && (
        <div className="filters">
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => onChange({ kind: 'assign', trip_id: trip.id, driver_id: null })}
          >
            {e.takeOff}
          </button>
          <select aria-label={e.swapWith} value={other} onChange={(ev) => setOther(ev.target.value)}>
            <option value="">{e.swapWith}…</option>
            {swappable.map((x) => (
              <option key={x.id} value={x.id}>
                {tripName(x)} — {names.get(x.driver_id ?? '')}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn"
            disabled={busy || !other}
            onClick={() => onChange({ kind: 'swap', trip_id: trip.id, other_id: other })}
          >
            {e.swap}
          </button>
        </div>
      )}
      <input
        type="search"
        aria-label={e.findDriver}
        placeholder={e.findDriver}
        value={q}
        onChange={(ev) => setQ(ev.target.value)}
      />
      {list.isPending && <p className="muted">{t.common.loading}</p>}
      {list.error && (
        <p className="error">
          {list.error instanceof ApiError ? list.error.message : t.common.error}
        </p>
      )}
      <ul className="editor-list">
        {found.map((c) => (
          <li key={c.driver_id}>
            <div>
              <strong>{c.full_name}</strong>{' '}
              <span className="muted small">
                {e.tripsNow(c.trips_count)}
                {c.drive_s !== null && ` · ${e.drive(Math.ceil(c.drive_s / 60))}`}
              </span>
              {c.reasons.map((r) => (
                <div key={r} className="warn">
                  {r}
                </div>
              ))}
            </div>
            {c.possible && (
              <button
                type="button"
                className={`btn btn-small ${c.reasons.length ? '' : 'btn-primary'}`}
                aria-label={`${c.reasons.length ? e.giveAnyway : e.give}: ${c.full_name}`}
                disabled={busy}
                onClick={() => onChange({ kind: 'assign', trip_id: trip.id, driver_id: c.driver_id })}
              >
                {c.reasons.length ? e.giveAnyway : e.give}
              </button>
            )}
          </li>
        ))}
      </ul>
      <Close onClose={onClose} />
    </Dialog>
  )
}

/** Человека — в другой рейс того же заведения или в «Без рейса». */
export function MoveDialog({
  draft,
  busy,
  error,
  onChange,
  onClose,
  person,
}: Props & { person: { item_id: string; full_name: string; exit_at: string; venue_id: string } }) {
  const names = new Map(draft.drivers.map((d) => [d.driver_id, d]))
  const from = draft.trips.find((x) => x.stops.some((s) => s.item_id === person.item_id))
  const trips = draft.trips.filter(
    (x) => x.venue_id === person.venue_id && x.id !== from?.id && x.state !== 'finished',
  )
  const move = (other_id: string | null) => onChange({ kind: 'move', item_id: person.item_id, other_id })
  return (
    <Dialog title={e.moveTitle(person.full_name, time(person.exit_at))}>
      <Failure error={error} />
      <ul className="editor-list">
        {trips.map((x) => {
          const d = names.get(x.driver_id ?? '')
          return (
            <li key={x.id}>
              <div>
                <strong>{tripName(x)}</strong>{' '}
                <span className="muted small">
                  {d?.full_name ?? e.noDriver} · {e.seats(x.stops.length, d?.seats ?? 6)}
                </span>
                <div className="muted small">{x.stops.map((s) => s.full_name).join(' → ')}</div>
              </div>
              <button
                type="button"
                className="btn btn-small btn-primary"
                aria-label={`${e.here}: ${x.label}`}
                disabled={busy}
                onClick={() => move(x.id)}
              >
                {e.here}
              </button>
            </li>
          )
        })}
      </ul>
      {trips.length === 0 && <p className="muted">{e.noOtherTrips}</p>}
      {from && (
        <button type="button" className="btn" disabled={busy} onClick={() => move(null)}>
          {e.toLoose}
        </button>
      )}
      <Close onClose={onClose} />
    </Dialog>
  )
}

/** Новый рейс: заведение → люди → водитель → время. */
export function AddDialog({ draft, busy, error, onChange, onClose, date }: Props & { date: string }) {
  const [venue, setVenue] = useState(draft.loose[0]?.venue_id ?? draft.venues[0]?.venue_id ?? '')
  const [items, setItems] = useState<string[]>([])
  const [driver, setDriver] = useState('')
  const [clock, setClock] = useState('')
  const people = [
    ...draft.loose
      .filter((p) => p.venue_id === venue)
      .map((p) => ({ ...p, where: e.looseShort })),
    ...draft.trips
      .filter((x) => x.venue_id === venue && x.state !== 'finished')
      .flatMap((x) => x.stops.map((s) => ({ ...s, where: x.label }))),
  ]
  const chosen = items.filter((i) => people.some((p) => p.item_id === i))
  return (
    <Dialog title={e.addTitle}>
      <Failure error={error} />
      <label className="field">
        <span>{t.employees.venue}</span>
        <select
          value={venue}
          onChange={(ev) => {
            setVenue(ev.target.value)
            setItems([])
          }}
        >
          {draft.venues.map((v) => (
            <option key={v.venue_id} value={v.venue_id}>
              {v.name}
            </option>
          ))}
        </select>
      </label>
      <fieldset className="checklist">
        <legend>{e.people}</legend>
        {people.length === 0 && <p className="muted small">{e.nobody}</p>}
        {people.map((p) => (
          <label key={p.item_id} className="checkbox">
            <input
              type="checkbox"
              checked={chosen.includes(p.item_id)}
              disabled={!chosen.includes(p.item_id) && chosen.length >= 6}
              onChange={() =>
                setItems(
                  chosen.includes(p.item_id)
                    ? chosen.filter((i) => i !== p.item_id)
                    : [...chosen, p.item_id],
                )
              }
            />
            {p.full_name}, {time(p.exit_at)} <span className="muted small">({p.where})</span>
          </label>
        ))}
      </fieldset>
      <label className="field">
        <span>{t.plan.driver}</span>
        <select value={driver} onChange={(ev) => setDriver(ev.target.value)}>
          <option value="">{e.noDriver}</option>
          {draft.drivers
            .filter((d) => d.working)
            .map((d) => (
              <option key={d.driver_id} value={d.driver_id}>
                {d.full_name} ({e.tripsNow(d.trips_count)}, {e.seatsTotal(d.seats ?? 0)})
              </option>
            ))}
        </select>
      </label>
      <label className="field">
        <span>{e.arrive}</span>
        <input type="time" value={clock} onChange={(ev) => setClock(ev.target.value)} />
        <span className="hint small">{e.arriveHint}</span>
      </label>
      <div className="modal-actions">
        <button type="button" className="btn" onClick={onClose}>
          {t.drivers.close}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy || chosen.length === 0}
          onClick={() =>
            onChange({
              kind: 'add',
              venue_id: venue,
              item_ids: chosen,
              driver_id: driver || null,
              arrive_at: clock ? shiftMoment(date, clock) : null,
            })
          }
        >
          {e.add}
        </button>
      </div>
    </Dialog>
  )
}

/** «Было → стало» и предупреждения: последнее, что видит админ перед публикацией. */
export function PublishDialog({
  draft,
  busy,
  error,
  onPublish,
  onClose,
}: {
  draft: Draft
  busy: boolean
  error: string | null
  onPublish: (confirmed: string[]) => void
  onClose: () => void
}) {
  const fresh = draft.warnings.filter((w) => w.new).map((w) => w.text)
  // Галочка относится к тем предупреждениям, которые админ видел: появились новые — снова снята.
  const [agreed, setAgreed] = useState('')
  const key = fresh.join('\n')
  const ok = fresh.length === 0 || agreed === key
  return (
    <Dialog title={e.publishTitle}>
      <Failure error={error} />
      <h3>{e.changesTitle}</h3>
      <ul>
        {draft.changes.map((c, i) => (
          <li key={i}>{c}</li>
        ))}
      </ul>
      {!draft.base_published && <p className="warn">{e.firstPublish}</p>}
      {fresh.length > 0 && (
        <>
          <h3>{t.plan.warnings(fresh.length)}</h3>
          <ul>
            {fresh.map((w) => (
              <li key={w} className="warn">
                {w}
              </li>
            ))}
          </ul>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={ok}
              onChange={(ev) => setAgreed(ev.target.checked ? key : '')}
            />
            {e.agree}
          </label>
        </>
      )}
      <p className="muted small">{e.callDrivers}</p>
      <div className="modal-actions">
        <button type="button" className="btn" onClick={onClose}>
          {e.backToEdit}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy || !ok || draft.changes.length === 0}
          onClick={() => onPublish(fresh)}
        >
          {t.plan.publish}
        </button>
      </div>
    </Dialog>
  )
}
