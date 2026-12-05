import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { t } from '../../strings'
import { getLive, type Live } from './api'
import { DriversMap } from './DriversMap'
import { age, color, driverInfo, positions } from './positions'

const m = t.map

function stepOf(live: Live | undefined, driverId: string): string | null {
  const run = live?.runs.find((r) => r.driver_id === driverId && r.step && !['done', 'cancelled'].includes(r.step))
  return run?.step ? t.runs.step[run.step] : null
}

/** Машины смены на карте: где каждая сейчас и что делает. */
export function MapTab({ date }: { date: string }) {
  const where = useQuery({
    queryKey: ['positions', date],
    queryFn: () => positions(date),
    refetchInterval: 15_000,
  })
  const live = useQuery({ queryKey: ['live', date], queryFn: () => getLive(date), refetchInterval: 15_000, retry: false })
  const list = useMemo(() => where.data ?? [], [where.data])
  const drivers = useMemo(
    () => list.map((p) => driverInfo(p, live.data?.runs ?? [], t.runs.step as Record<string, string>)),
    [list, live.data],
  )
  return (
    <div className="plan">
      {where.isPending && <p className="muted">{t.common.loading}</p>}
      {where.data && list.length === 0 && <p className="muted">{m.empty}</p>}
      <DriversMap drivers={drivers} />
      {list.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>{t.plan.driver}</th>
              <th>{m.step}</th>
              <th>{m.seen}</th>
            </tr>
          </thead>
          <tbody>
            {list.map((p) => (
              <tr key={p.driver_id}>
                <td>
                  <span className="dot" style={{ background: color(p) }} /> {p.full_name}
                </td>
                <td>{p.on_shift ? (stepOf(live.data, p.driver_id) ?? m.between) : m.finished}</td>
                <td className={p.on_shift && p.age_s > 120 ? 'error' : ''}>
                  {age(p.age_s)}
                  {p.on_shift && p.age_s > 120 && ` — ${m.lost}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
