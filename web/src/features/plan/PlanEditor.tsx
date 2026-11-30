import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { t } from '../../strings'
import { formatDistance } from '../roadmap/geometry'
import {
  changeDraft,
  discardDraft,
  getDraft,
  publishDraft,
  undoDraft,
  type Change,
  type Draft,
  type DraftPerson,
  type DraftTrip,
} from './draftApi'
import { AddDialog, GiveDialog, MoveDialog, PublishDialog } from './EditorDialogs'
import { time } from './time'

const e = t.editor
const CHANGED_ELSEWHERE = ['draft_changed', 'draft_not_found', 'draft_stale']

type Open =
  | { kind: 'give'; trip: string }
  | { kind: 'move'; person: DraftPerson }
  | { kind: 'add' }
  | { kind: 'publish' }

function TripRow({
  trip,
  warnings,
  busy,
  onOpen,
  onChange,
}: {
  trip: DraftTrip
  warnings: string[]
  busy: boolean
  onOpen: (open: Open) => void
  onChange: (change: Change) => void
}) {
  const locked = trip.state === 'finished'
  const ids = trip.stops.map((s) => s.item_id)
  const up = (i: number) => [...ids.slice(0, i - 1), ids[i], ids[i - 1], ...ids.slice(i + 1)]
  return (
    <li className={`editor-trip ${trip.edited ? 'editor-edited' : ''}`} aria-label={trip.label}>
      <div className="editor-trip-head">
        <span>
          <strong>
            {time(trip.arrive_at)}–{time(trip.end_at)} {trip.label}
          </strong>{' '}
          <span className="muted small">{formatDistance(trip.distance_m)}</span>{' '}
          {trip.state !== 'planned' && <span className="badge badge-off">{e.state[trip.state]}</span>}
          {trip.edited && <span className="badge badge-warn">{e.edited}</span>}
        </span>
        {!locked && (
          <span className="actions">
            <button
              type="button"
              className="btn btn-small"
              disabled={busy}
              onClick={() => onOpen({ kind: 'give', trip: trip.id })}
            >
              {trip.driver_id ? e.giveOther : e.give}
            </button>
            <button
              type="button"
              className="btn btn-small btn-danger"
              disabled={busy}
              onClick={() =>
                window.confirm(e.confirmDelete(trip.label, trip.stops.length)) &&
                onChange({ kind: 'delete', trip_id: trip.id })
              }
            >
              {e.remove}
            </button>
          </span>
        )}
      </div>
      {warnings.map((w) => (
        <div key={w} className="warn">
          {w}
        </div>
      ))}
      <ol className="editor-people">
        {trip.stops.map((s, i) => (
          <li key={s.item_id}>
            {s.full_name}{' '}
            <span className="muted small">{e.exitAndDrop(time(s.exit_at), time(s.eta))}</span>
            {!locked && (
              <>
                {i > 0 && (
                  <button
                    type="button"
                    className="btn btn-small"
                    aria-label={`${e.earlier}: ${s.full_name}`}
                    title={e.earlier}
                    disabled={busy}
                    onClick={() => onChange({ kind: 'order', trip_id: trip.id, item_ids: up(i) })}
                  >
                    ↑
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-small"
                  aria-label={`${e.move}: ${s.full_name}`}
                  disabled={busy}
                  onClick={() =>
                    onOpen({ kind: 'move', person: { ...s, venue_id: trip.venue_id } })
                  }
                >
                  {e.move}
                </button>
              </>
            )}
          </li>
        ))}
      </ol>
    </li>
  )
}

/** Ручная правка плана. Водители видят прежний план, пока админ не опубликует. */
export function PlanEditor({
  date,
  initial,
  onDone,
}: {
  date: string
  initial: Draft
  onDone: () => void
}) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState<Open | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [onlyEdited, setOnlyEdited] = useState(false)
  const key = ['draft', date]
  const query = useQuery({
    queryKey: key,
    queryFn: () => getDraft(date),
    initialData: initial as Draft | null,
    refetchInterval: busy ? false : 15_000,
    retry: false,
  })
  const draft = query.data

  async function run(action: (d: Draft) => Promise<Draft | null>) {
    if (!draft) return
    setBusy(true)
    setError(null)
    await queryClient.cancelQueries({ queryKey: key })
    try {
      const next = await action(draft)
      if (next) {
        queryClient.setQueryData(key, next)
        setOpen(null)
      } else {
        queryClient.removeQueries({ queryKey: key })
        onDone()
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.common.error)
      // Правил другой админ или появились предупреждения — показываем то, что есть на самом деле.
      if (err instanceof ApiError && err.status === 409) {
        if (CHANGED_ELSEWHERE.includes(err.code)) setOpen(null)
        await queryClient.invalidateQueries({ queryKey: key })
      }
    } finally {
      setBusy(false)
    }
  }
  const change = (c: Change) => void run((d) => changeDraft(d, c))
  const show = (next: Open | null) => {
    setError(null)
    setOpen(next)
  }

  if (!draft) {
    return (
      <div className="plan">
        <p className="warn">{e.closedElsewhere}</p>
        <div>
          <button type="button" className="btn" onClick={onDone}>
            {e.toPlan}
          </button>
        </div>
      </div>
    )
  }

  const stale = query.error instanceof ApiError && query.error.code === 'draft_stale'
  const warned = new Map<string, string[]>()
  for (const w of draft.warnings) {
    const last = w.trip_ids.at(-1)
    if (last) warned.set(last, [...(warned.get(last) ?? []), w.text])
  }
  const needle = q.trim().toLowerCase()
  const visible = (trip: DraftTrip, name: string) =>
    (!onlyEdited || trip.edited) &&
    (!needle ||
      [name, trip.label, ...trip.stops.map((s) => s.full_name)].some((x) =>
        x.toLowerCase().includes(needle),
      ))
  const row = (trip: DraftTrip) => (
    <TripRow
      key={trip.id}
      trip={trip}
      warnings={warned.get(trip.id) ?? []}
      busy={busy}
      onOpen={show}
      onChange={change}
    />
  )
  const noDriver = draft.trips.filter((x) => !x.driver_id && visible(x, e.noDriver))
  const givenTrip = open?.kind === 'give' ? draft.trips.find((x) => x.id === open.trip) : undefined
  const general = draft.warnings.filter((w) => w.new && w.trip_ids.length === 0)
  const props = { draft, busy, error, onChange: change, onClose: () => show(null) }

  return (
    <div className="plan">
      <div className="plan-head editor-bar">
        <div>
          <h2>{e.title(draft.changes.length)}</h2>
          <p className="muted small">{draft.base_published ? e.driversSeeOld : e.notPublishedYet}</p>
        </div>
        <div className="plan-actions">
          <button type="button" className="btn" disabled={busy} onClick={() => show({ kind: 'add' })}>
            {e.addTitle}
          </button>
          <button
            type="button"
            className="btn"
            disabled={busy || !draft.undo}
            title={draft.undo ?? undefined}
            onClick={() => void run(undoDraft)}
          >
            {e.undo}
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={busy}
            onClick={() =>
              (!draft.undo || window.confirm(e.confirmDiscard)) &&
              void run(async (d) => {
                await discardDraft(d)
                return null
              })
            }
          >
            {draft.undo ? e.discard : e.cancel}
          </button>
          <button type="button" className="btn" disabled={busy} onClick={onDone}>
            {e.later}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || draft.changes.length === 0}
            onClick={() => show({ kind: 'publish' })}
          >
            {t.plan.publish}
          </button>
        </div>
      </div>

      {error && !open && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {stale && <p className="warn">{query.error?.message}</p>}
      {draft.undo && <p className="muted small">{e.last(draft.undo, draft.updated_by)}</p>}
      {general.length > 0 && (
        <details className="card side-card" open={general.length <= 5}>
          <summary>{t.plan.warnings(general.length)}</summary>
          <ul>
            {general.map((w) => (
              <li key={w.text}>{w.text}</li>
            ))}
          </ul>
        </details>
      )}

      {draft.loose.length > 0 && (
        <section className="card side-card" aria-label={e.loose}>
          <h3>
            {e.loose} ({draft.loose.length})
          </h3>
          <ul className="editor-people">
            {draft.loose.map((p) => (
              <li key={p.item_id}>
                {p.full_name}{' '}
                <span className="muted small">
                  {draft.venues.find((v) => v.venue_id === p.venue_id)?.name}, {time(p.exit_at)}
                </span>
                <button
                  type="button"
                  className="btn btn-small"
                  aria-label={`${e.seat}: ${p.full_name}`}
                  disabled={busy}
                  onClick={() => show({ kind: 'move', person: p })}
                >
                  {e.seat}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="filters">
        <input
          type="search"
          aria-label={e.search}
          placeholder={e.search}
          value={q}
          onChange={(ev) => setQ(ev.target.value)}
        />
        <label className="checkbox">
          <input
            type="checkbox"
            checked={onlyEdited}
            onChange={(ev) => setOnlyEdited(ev.target.checked)}
          />
          {e.onlyEdited}
        </label>
      </div>

      {noDriver.length > 0 && (
        <section className="card side-card" aria-label={e.noDriverTitle}>
          <h3>{t.plan.uncovered(noDriver.length)}</h3>
          <ul className="legs">{noDriver.map(row)}</ul>
        </section>
      )}
      {draft.drivers.map((d) => {
        const trips = draft.trips.filter(
          (x) => x.driver_id === d.driver_id && visible(x, d.full_name),
        )
        if (trips.length === 0) return null
        return (
          <section key={d.driver_id} className="card side-card" aria-label={d.full_name}>
            <h3>
              {d.full_name}{' '}
              <span className="muted small">
                {e.tripsNow(d.trips_count)}
                {d.seats ? `, ${e.seatsTotal(d.seats)}` : ''}
              </span>{' '}
              {!d.working && <span className="badge badge-off">{e.notWorking}</span>}
            </h3>
            <ul className="legs">{trips.map(row)}</ul>
          </section>
        )
      })}

      {open?.kind === 'give' && givenTrip && <GiveDialog {...props} trip={givenTrip} />}
      {open?.kind === 'move' && <MoveDialog {...props} person={open.person} />}
      {open?.kind === 'add' && <AddDialog {...props} date={date} />}
      {open?.kind === 'publish' && (
        <PublishDialog
          draft={draft}
          busy={busy}
          error={error}
          onClose={() => show(null)}
          onPublish={(confirmed) =>
            void run(async (d) => {
              await publishDraft(d, confirmed)
              return null
            })
          }
        />
      )}
    </div>
  )
}
