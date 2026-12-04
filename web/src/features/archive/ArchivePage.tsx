import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { t } from '../../strings'
import { todayShift } from '../shift/api'
import { time } from '../plan/time'
import { allVenues } from '../venues/api'
import { api } from '../../api/client'
import type { Page } from '../venues/api'
import { archiveExcel, archiveSummary, archiveTrips, type ArchiveFilters, type Totals } from './api'

const a = t.archive
const BADGE: Record<string, string> = {
  done: 'badge-ok',
  cancelled: 'badge-warn',
  heading: 'badge-warn',
  waiting: 'badge-warn',
  driving: 'badge-warn',
}

function shiftDaysAgo(days: number): string {
  const d = new Date(`${todayShift()}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() - days)
  return d.toISOString().slice(0, 10)
}

function Row({ name, x }: { name: string; x: Totals }) {
  return (
    <tr>
      <td>{name}</td>
      <td>{x.trips}</td>
      <td>{x.done}</td>
      <td>{x.cancelled}</td>
      <td>{x.not_marked}</td>
      <td>
        {x.people_came} / {x.people_planned}
      </td>
      <td>{x.distance_km}</td>
    </tr>
  )
}

function TotalsTable({ rows }: { rows: { name: string; x: Totals }[] }) {
  return (
    <table className="table">
      <thead>
        <tr>
          <th />
          <th>{a.trips}</th>
          <th>{a.done}</th>
          <th>{a.cancelled}</th>
          <th>{a.notMarked}</th>
          <th>{a.came}</th>
          <th>{a.km}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <Row key={r.name} name={r.name} x={r.x} />
        ))}
      </tbody>
    </table>
  )
}

/** Архив компании: что было на самом деле, итоги и выгрузка в Excel. */
export function ArchivePage() {
  const [filters, setFilters] = useState<ArchiveFilters>(() => ({
    from: shiftDaysAgo(6),
    to: todayShift(),
    driverId: '',
    venueId: '',
  }))
  const [view, setView] = useState<'trips' | 'drivers' | 'venues'>('trips')
  const venues = useQuery({ queryKey: ['all-venues'], queryFn: allVenues })
  const drivers = useQuery({
    queryKey: ['drivers-for-archive'],
    // Все водители (их около 170), а не первая страница списка.
    queryFn: () => api<Page<{ id: string; full_name: string }>>('/drivers?limit=200&active=true'),
  })
  const trips = useQuery({
    queryKey: ['archive', filters],
    queryFn: () => archiveTrips(filters),
    placeholderData: keepPreviousData,
  })
  const summary = useQuery({
    queryKey: ['archive-summary', filters],
    queryFn: () => archiveSummary(filters),
    placeholderData: keepPreviousData,
  })
  const excel = useMutation({
    mutationFn: async () => {
      const url = URL.createObjectURL(await archiveExcel(filters))
      const link = document.createElement('a')
      link.href = url
      link.download = `homeway-архив-${filters.from}-${filters.to}.xlsx`
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    },
  })
  const set = (patch: Partial<ArchiveFilters>) => setFilters((f) => ({ ...f, ...patch }))
  const error = trips.error ?? summary.error ?? excel.error

  return (
    <section>
      <header className="page-header">
        <h1>{a.title}</h1>
        <button
          type="button"
          className="btn btn-primary"
          disabled={excel.isPending}
          onClick={() => excel.mutate()}
        >
          {excel.isPending ? t.common.loading : a.excel}
        </button>
      </header>
      <div className="filters">
        <label className="inline-field">
          {a.from}
          <input type="date" value={filters.from} onChange={(e) => e.target.value && set({ from: e.target.value })} />
        </label>
        <label className="inline-field">
          {a.to}
          <input type="date" value={filters.to} onChange={(e) => e.target.value && set({ to: e.target.value })} />
        </label>
        <select aria-label={a.driver} value={filters.driverId} onChange={(e) => set({ driverId: e.target.value })}>
          <option value="">{a.allDrivers}</option>
          {(drivers.data?.items ?? []).map((d) => (
            <option key={d.id} value={d.id}>
              {d.full_name}
            </option>
          ))}
        </select>
        <select aria-label={a.venue} value={filters.venueId} onChange={(e) => set({ venueId: e.target.value })}>
          <option value="">{a.allVenues}</option>
          {(venues.data ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>
      </div>
      <p className="muted small">{a.hint}</p>
      {error && (
        <p className="error" role="alert">
          {error instanceof ApiError ? error.message : t.common.error}
        </p>
      )}
      {summary.data && <TotalsTable rows={[{ name: a.total, x: summary.data.total }]} />}

      <div className="tabs" role="tablist">
        {(['trips', 'drivers', 'venues'] as const).map((v) => (
          <button
            key={v}
            type="button"
            role="tab"
            aria-selected={view === v}
            className={view === v ? 'tab active' : 'tab'}
            onClick={() => setView(v)}
          >
            {a.views[v]}
          </button>
        ))}
      </div>

      {view === 'drivers' && summary.data && (
        <TotalsTable rows={summary.data.drivers.map((d) => ({ name: d.full_name, x: d }))} />
      )}
      {view === 'venues' && summary.data && (
        <TotalsTable rows={summary.data.venues.map((v) => ({ name: v.name, x: v }))} />
      )}
      {view === 'trips' && trips.data && (
        <table className="table">
          <thead>
            <tr>
              <th>{a.date}</th>
              <th>{a.venue}</th>
              <th>{a.driver}</th>
              <th>{a.meeting}</th>
              <th>{a.result}</th>
              <th>{a.people}</th>
            </tr>
          </thead>
          <tbody>
            {trips.data.length === 0 && (
              <tr>
                <td colSpan={6} className="muted center">
                  {a.empty}
                </td>
              </tr>
            )}
            {trips.data.map((x) => (
              <tr key={x.run_id}>
                <td className="nowrap">{x.shift_date}</td>
                <td>{x.venue_name}</td>
                <td>
                  {x.driver_name ?? '—'}
                  {x.car && <div className="muted small">{x.car}</div>}
                </td>
                <td className="nowrap">
                  {time(x.meeting_at)}
                  <div className="muted small">
                    {a.times(
                      x.arrived_at ? time(x.arrived_at) : '—',
                      x.departed_at ? time(x.departed_at) : '—',
                      x.finished_at ? time(x.finished_at) : '—',
                    )}
                  </div>
                </td>
                <td>
                  <span className={`badge ${BADGE[x.step ?? ''] ?? 'badge-off'}`}>
                    {a.step[x.step ?? 'none']}
                  </span>
                  {x.by_admin && <div className="muted small">{a.byAdmin}</div>}
                </td>
                <td className="small">
                  {x.people.map((p) => (
                    <div key={p.item_id} className={p.came === false ? 'muted' : ''}>
                      {p.came === true ? '✓' : p.came === false ? '✗' : '·'} {p.full_name}
                    </div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
