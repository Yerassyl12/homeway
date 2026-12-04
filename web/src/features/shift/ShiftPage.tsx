import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { prettyPhone } from '../../lib/phone'
import { formatAlmaty } from '../../lib/time'
import { t } from '../../strings'
import {
  clearAbsent,
  setAbsent,
  setTarget,
  shiftDrivers,
  shiftSummary,
  todayShift,
  type DriverShift,
  type VenueSummary,
} from './api'
import { PlanTab } from '../plan/PlanTab'
import { ContactForm } from '../trips/ContactForm'
import { MapTab } from '../trips/MapTab'
import { VenueShiftDialog } from './VenueShiftDialog'

const BADGE: Record<VenueSummary['answer'], string> = {
  on_time: 'badge-ok',
  late: 'badge-warn',
  none: 'badge-off',
}

function DriversTab({ date }: { date: string }) {
  const queryClient = useQueryClient()
  const drivers = useQuery({ queryKey: ['shift-drivers', date], queryFn: () => shiftDrivers(date) })
  const toggle = useMutation({
    mutationFn: async (d: DriverShift) => {
      if (d.absent) return clearAbsent(date, d.driver_id)
      const reason = window.prompt(t.shift.reasonPrompt)
      if (reason?.trim()) await setAbsent(date, d.driver_id, reason.trim())
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['shift-drivers', date] }),
  })
  const target = useMutation({
    mutationFn: (v: { id: string; trips: number | null }) => setTarget(date, v.id, v.trips),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['shift-drivers', date] }),
  })
  if (drivers.isPending) return <p className="muted">{t.common.loading}</p>
  return (
    <table className="table">
      <thead>
        <tr>
          <th>{t.shift.driver}</th>
          <th>{t.users.phone}</th>
          <th>{t.shift.status}</th>
          <th>{t.plan.tripsToday}</th>
          <th>{t.users.actions}</th>
        </tr>
      </thead>
      <tbody>
        {(drivers.data ?? []).map((d) => (
          <tr key={d.driver_id} className={d.absent ? 'row-inactive' : ''}>
            <td>{d.full_name}</td>
            <td className="nowrap">{prettyPhone(d.phone)}</td>
            <td>
              {d.absent ? (
                <span className="badge badge-off">{t.shift.absent(d.reason)}</span>
              ) : d.complete ? (
                <span className="badge badge-ok">{t.shift.works}</span>
              ) : (
                <span className="badge badge-warn">{t.shift.incomplete}</span>
              )}
            </td>
            <td>
              <input
                key={d.target ?? 'none'}
                type="number"
                min={1}
                max={99}
                aria-label={`${t.plan.tripsToday}: ${d.full_name}`}
                placeholder={t.plan.asAssigned}
                defaultValue={d.target ?? ''}
                disabled={d.absent}
                onBlur={(e) => {
                  const trips = e.target.value ? Number(e.target.value) : null
                  if (trips !== d.target) target.mutate({ id: d.driver_id, trips })
                }}
              />
            </td>
            <td className="actions">
              <button
                type="button"
                className={`btn btn-small ${d.absent ? '' : 'btn-danger'}`}
                onClick={() => toggle.mutate(d)}
              >
                {d.absent ? t.shift.markBack : t.shift.markAbsent}
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function ShiftPage() {
  const [date, setDate] = useState(todayShift())
  const [tab, setTab] = useState<'venues' | 'drivers' | 'plan' | 'map'>('venues')
  const [open, setOpen] = useState<string | null>(null)
  const summary = useQuery({
    queryKey: ['shift-summary', date],
    queryFn: () => shiftSummary(date),
    refetchInterval: 30_000,
  })

  return (
    <section>
      <header className="page-header">
        <h1>{t.shift.title}</h1>
        <label className="inline-field">
          {t.shift.date}
          <input type="date" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} />
        </label>
      </header>
      <p className="muted small">{t.shift.deadlines}</p>
      <div className="tabs" role="tablist">
        {(['venues', 'drivers', 'plan', 'map'] as const).map((value) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={tab === value}
            className={tab === value ? 'tab active' : 'tab'}
            onClick={() => setTab(value)}
          >
            {{ venues: t.shift.venuesTab, drivers: t.shift.driversTab, plan: t.plan.tab, map: t.map.tab }[value]}
          </button>
        ))}
      </div>

      {tab === 'map' ? (
        <MapTab date={date} />
      ) : tab === 'plan' ? (
        <PlanTab date={date} />
      ) : tab === 'drivers' ? (
        <>
          <ContactForm />
          <DriversTab date={date} />
        </>
      ) : (
        <>
          {summary.isPending && <p className="muted">{t.common.loading}</p>}
          {summary.data && (
            <table className="table">
              <thead>
                <tr>
                  <th>{t.shift.venue}</th>
                  <th>{t.shift.answer}</th>
                  <th>{t.shift.expected}</th>
                  <th>{t.shift.selected}</th>
                  <th>{t.shift.late}</th>
                  <th>{t.users.actions}</th>
                </tr>
              </thead>
              <tbody>
                {summary.data.venues.length === 0 && (
                  <tr>
                    <td colSpan={6} className="muted center">
                      {t.shift.empty}
                    </td>
                  </tr>
                )}
                {summary.data.venues.map((v) => (
                  <tr key={v.venue_id}>
                    <td>
                      <strong>{v.venue_name}</strong>
                    </td>
                    <td>
                      <span className={`badge ${BADGE[v.answer]}`}>{t.shift.answers[v.answer]}</span>
                      {v.answered_at && <div className="muted small">{formatAlmaty(v.answered_at)}</div>}
                    </td>
                    <td>
                      {v.needed === null ? '—' : v.needed ? t.shift.needed(v.expected_people) : t.shift.notNeeded}
                    </td>
                    <td>{v.selected}</td>
                    <td>{v.late_changes || '—'}</td>
                    <td className="actions">
                      <button type="button" className="btn btn-small" onClick={() => setOpen(v.venue_id)}>
                        {t.shift.open}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      {open && <VenueShiftDialog venueId={open} date={date} onClose={() => setOpen(null)} />}
    </section>
  )
}
