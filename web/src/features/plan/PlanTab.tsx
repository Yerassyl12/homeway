import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { formatAlmaty } from '../../lib/time'
import { t } from '../../strings'
import { formatDistance } from '../roadmap/geometry'
import {
  applyRecommendation,
  buildPlan,
  getPlan,
  getRecommendations,
  nobodyCame,
  publishPlan,
  type Plan,
  type PlanTrip,
} from './api'
import { openDraft, type Draft } from './draftApi'
import { PlanEditor } from './PlanEditor'
import { time } from './time'
import { getLive, type LiveRun } from '../trips/api'
import { LivePanel } from '../trips/LivePanel'
import { RunDialog } from '../trips/RunDialog'

const BADGE = {
  heading: 'badge-warn',
  waiting: 'badge-warn',
  driving: 'badge-warn',
  done: 'badge-ok',
  cancelled: 'badge-off',
}

function Trip({
  trip,
  onNobody,
  run,
  onManage,
}: {
  trip: PlanTrip
  onNobody?: () => void
  run?: LiveRun
  onManage?: () => void
}) {
  const came = new Map(run?.people.map((p) => [p.item_id, p.came]))
  return (
    <li className="plan-trip">
      <div>
        <strong>
          {time(trip.arrive_at)}–{time(trip.end_at)} {trip.label}
        </strong>{' '}
        <span className="muted small">
          {t.plan.people(trip.stops.length)} · {formatDistance(trip.distance_m)}
        </span>
        {run?.step && <span className={`badge ${BADGE[run.step]}`}>{t.runs.step[run.step]}</span>}
        {onManage && (
          <button type="button" className="btn btn-small" onClick={onManage}>
            {t.runs.manage}
          </button>
        )}
        {onNobody && (
          <button type="button" className="btn btn-small" onClick={onNobody}>
            {t.plan.nobodyCame}
          </button>
        )}
      </div>
      <div className="muted small">
        {trip.stops
          .map((s) =>
            came.get(s.item_id) === false
              ? `${s.full_name} (${t.runs.didNotCome})`
              : `${s.full_name} ${time(s.eta)}`,
          )
          .join(' → ')}
      </div>
    </li>
  )
}

function title(plan: Plan): string {
  if (plan.kind === 'preliminary') return t.plan.preliminary
  return plan.published_at
    ? t.plan.published(plan.version, formatAlmaty(plan.published_at))
    : t.plan.draft(plan.version)
}

/** План смены: построить, проверить, опубликовать, применить рекомендации. */
export function PlanTab({ date }: { date: string }) {
  const queryClient = useQueryClient()
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<{ date: string; draft: Draft } | null>(null)

  const query = useQuery({
    queryKey: ['plan', date],
    queryFn: () => getPlan(date),
    refetchInterval: 30_000,
  })
  const plan = query.data ?? null
  const live = plan?.kind === 'final' && plan.status === 'published'
  const recs = useQuery({
    queryKey: ['recommendations', date, plan?.id],
    queryFn: () => getRecommendations(date),
    enabled: live && plan.outdated,
    refetchInterval: 30_000,
    retry: false,
  })

  const liveQuery = useQuery({
    queryKey: ['live', date],
    queryFn: () => getLive(date),
    enabled: live,
    refetchInterval: 15_000,
    retry: false,
  })
  const runs = new Map(liveQuery.data?.runs.map((r) => [r.trip_id, r]))
  const [managing, setManaging] = useState<string | null>(null)

  async function run(message: string, action: () => Promise<unknown>) {
    setBusy(message)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      await queryClient.invalidateQueries({ queryKey: ['plan', date] })
      await queryClient.invalidateQueries({ queryKey: ['recommendations', date] })
      setBusy(null)
    }
  }
  const build = (kind: Plan['kind'], discardEdits = false) =>
    run(t.plan.building, () => buildPlan(date, kind, discardEdits))

  function rebuild() {
    const edits = plan?.edits ?? 0
    if (edits > 0 && !window.confirm(t.plan.confirmLoseEdits(edits))) return
    if (edits === 0 && live && !window.confirm(t.plan.confirmRebuild)) return
    void build('final', edits > 0)
  }

  const edit = () =>
    run(t.common.loading, async () => {
      const draft = await openDraft(date)
      queryClient.setQueryData(['draft', date], draft)
      setEditing({ date, draft })
    })
  // Правка открыта для своей даты: сменили дату — показываем план новой.
  if (editing && editing.date === date) {
    return (
      <PlanEditor
        key={editing.draft.id}
        date={date}
        initial={editing.draft}
        onDone={() => {
          setEditing(null)
          void queryClient.invalidateQueries({ queryKey: ['plan', date] })
        }}
      />
    )
  }

  if (query.isPending) return <p className="muted">{t.common.loading}</p>
  if (query.isError) return <p className="error">{t.common.error}</p>

  const trips = plan?.drivers.flatMap((d) => d.trips) ?? []
  const managed = [...trips, ...(plan?.uncovered ?? [])].find((x) => x.id === managing)
  const managedRun = managing ? runs.get(managing) : undefined
  const working = plan?.drivers.filter((d) => d.trips_count > 0).length ?? 0
  return (
    <div className="plan">
      <div className="plan-head">
        <h2>{plan ? title(plan) : t.plan.none}</h2>
        <div className="plan-actions">
          {!live && (
            <button
              type="button"
              className="btn"
              disabled={busy !== null}
              onClick={() => void build('preliminary')}
            >
              {t.plan.buildPreliminary}
            </button>
          )}
          {plan?.can_rebuild !== false && (
            <button type="button" className="btn" disabled={busy !== null} onClick={rebuild}>
              {plan?.kind === 'final' ? t.plan.rebuild : t.plan.buildFinal}
            </button>
          )}
          {plan?.kind === 'final' && (
            <button
              type="button"
              className={`btn ${live ? 'btn-primary' : ''}`}
              disabled={busy !== null}
              onClick={() => void edit()}
            >
              {plan.edits > 0 ? t.editor.resume(plan.edits) : t.editor.start}
            </button>
          )}
          {plan?.kind === 'final' && plan.status === 'draft' && (
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy !== null || plan.outdated || plan.edits > 0}
              onClick={() =>
                window.confirm(t.plan.confirmPublish) &&
                void run(t.common.loading, () => publishPlan(plan.id))
              }
            >
              {t.plan.publish}
            </button>
          )}
        </div>
      </div>

      {busy && <p className="muted">{busy}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {plan && plan.edits > 0 && <p className="warn">{t.editor.unpublished(plan.edits)}</p>}
      {plan?.outdated && <p className="warn">{t.plan.outdated}</p>}

      {live && liveQuery.data && <LivePanel date={date} live={liveQuery.data} />}
      {live && plan.outdated && (
        <section className="card side-card" aria-label={t.plan.recommendations}>
          <h3>{t.plan.recommendations}</h3>
          {recs.isPending && <p className="muted">{t.plan.searching}</p>}
          {recs.error && (
            <p className="error">
              {recs.error instanceof ApiError ? recs.error.message : t.common.error}
            </p>
          )}
          {recs.data?.map((r) => (
            <div key={r.id} className="recommendation">
              <div>
                <strong>{r.title}</strong>
                <ul>
                  {r.effects.map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
                {r.uncovered > 0 && <p className="warn">{t.plan.leftUncovered(r.uncovered)}</p>}
              </div>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy !== null}
                onClick={() =>
                  window.confirm(t.plan.confirmApply(r.title)) &&
                  void run(t.common.loading, () => applyRecommendation(r.id))
                }
              >
                {t.plan.apply}
              </button>
            </div>
          ))}
        </section>
      )}

      {plan && plan.warnings.length > 0 && (
        <details className="card side-card" open={plan.warnings.length <= 5}>
          <summary>{t.plan.warnings(plan.warnings.length)}</summary>
          <ul>
            {plan.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </details>
      )}

      {plan && plan.uncovered.length > 0 && (
        <section className="card side-card">
          <h3>{t.plan.uncovered(plan.uncovered.length)}</h3>
          <ul className="legs">
            {plan.uncovered.map((trip) => (
              <Trip key={trip.id} trip={trip} />
            ))}
          </ul>
        </section>
      )}

      {plan && (
        <>
          {plan.kind === 'final' && (
            <p className="muted">
              {t.plan.total(
                trips.length,
                working,
                formatDistance(trips.reduce((sum, x) => sum + x.distance_m, 0)),
              )}
            </p>
          )}
          <table className="table">
            <thead>
              <tr>
                <th>{t.plan.driver}</th>
                <th>{t.plan.trips}</th>
                <th>{t.plan.route}</th>
              </tr>
            </thead>
            <tbody>
              {plan.drivers.map((d) => (
                <tr key={d.driver_id}>
                  <td>{d.full_name}</td>
                  <td>
                    <strong>{d.trips_count}</strong>
                    {plan.kind === 'final' && d.promised !== null && d.promised !== d.trips_count && (
                      <span className="badge badge-warn">{t.plan.promised(d.promised)}</span>
                    )}
                  </td>
                  <td>
                    {plan.kind === 'preliminary' ? (
                      d.venues.map((v) => `${v.venue_name} × ${v.trips}`).join(', ') || '—'
                    ) : (
                      <ul className="legs">
                        {d.trips.map((trip) => (
                          <Trip
                            key={trip.id}
                            trip={trip}
                            run={runs.get(trip.id)}
                            onManage={
                              live && runs.has(trip.id) ? () => setManaging(trip.id) : undefined
                            }
                            onNobody={
                              live && !busy && !runs.get(trip.id)?.step
                                ? () =>
                                    window.confirm(t.plan.confirmNobody(trip.label)) &&
                                    void run(t.plan.searching, () => nobodyCame(trip.id))
                                : undefined
                            }
                          />
                        ))}
                      </ul>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {managed && managedRun && (
        <RunDialog
          key={managed.id}
          date={date}
          label={managed.label}
          stops={managed.stops}
          run={managedRun}
          onClose={() => setManaging(null)}
        />
      )}
    </div>
  )
}
