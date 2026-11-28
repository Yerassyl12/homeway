import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import type { Point } from '../../api/geo'
import { MapView, type MapCircle, type MapMarker } from '../../components/MapView'
import { formatAlmaty } from '../../lib/time'
import { t } from '../../strings'
import { checkRoute, endClosure, listClosures, routingStatus, type Closure } from './api'
import { ClosureForm } from './ClosureForm'
import { circleRing, decodePolyline6 } from './geometry'
import { RouteChecker } from './RouteChecker'

type Mode = 'closures' | 'route'
const MAX_POINTS = 10

function ClosureList({ state, onEnd }: { state: 'active' | 'past'; onEnd: (c: Closure) => void }) {
  const query = useQuery({ queryKey: ['closures', state], queryFn: () => listClosures(state) })
  if (query.isPending) return <p className="muted">{t.common.loading}</p>
  if (query.isError) return <p className="error">{t.common.error}</p>
  if (query.data.length === 0) return <p className="muted">{t.roadmap.none}</p>
  return (
    <ul className="closure-list">
      {query.data.map((c) => (
        <li key={c.id}>
          <div>
            <strong>{c.reason}</strong> <span className="muted small">· {c.radius_m} м</span>
          </div>
          <div className="muted small">
            {c.ended_at
              ? t.roadmap.endedAt(formatAlmaty(c.ended_at))
              : c.ends_at
                ? t.roadmap.endsAt(formatAlmaty(c.ends_at))
                : t.roadmap.endsNever}
            {c.created_by_name &&
              ` · ${t.roadmap.by(c.source === 'driver' ? t.roadmap.driverSource : c.created_by_name)}`}
          </div>
          {c.active && (
            <button
              type="button"
              className="btn btn-small btn-danger"
              onClick={() => window.confirm(t.roadmap.confirmEnd(c.reason)) && onEnd(c)}
            >
              {t.roadmap.end}
            </button>
          )}
        </li>
      ))}
    </ul>
  )
}

export function RoadMapPage() {
  const queryClient = useQueryClient()
  const [mode, setMode] = useState<Mode>('closures')
  const [draft, setDraft] = useState<Point | null>(null)
  const [radius, setRadius] = useState(50)
  const [listState, setListState] = useState<'active' | 'past'>('active')
  const [points, setPoints] = useState<Point[]>([])

  const status = useQuery({ queryKey: ['routing-status'], queryFn: routingStatus })
  const active = useQuery({ queryKey: ['closures', 'active'], queryFn: () => listClosures('active') })
  const route = useQuery({
    queryKey: ['route', points],
    queryFn: () => checkRoute(points),
    enabled: mode === 'route' && points.length >= 2,
    retry: false,
  })

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['closures'] })
    void queryClient.invalidateQueries({ queryKey: ['routing-status'] })
    void queryClient.invalidateQueries({ queryKey: ['route'] })
  }
  const end = useMutation({ mutationFn: (c: Closure) => endClosure(c.id), onSuccess: refresh })

  const circles = useMemo<MapCircle[]>(() => {
    const list: MapCircle[] = (active.data ?? []).map((c) => ({
      id: c.id,
      ring: circleRing(c.center, c.radius_m),
    }))
    if (draft) list.push({ id: 'draft', ring: circleRing(draft, radius), draft: true })
    return list
  }, [active.data, draft, radius])

  const markers = useMemo<MapMarker[]>(
    () =>
      mode === 'route'
        ? points.map((p, i) => ({
            id: `p${i}`,
            point: p,
            label: String.fromCharCode(65 + i),
            color: i === 0 ? '#1a7f37' : '#1f6feb',
          }))
        : [],
    [mode, points],
  )

  const line = useMemo(
    () => (mode === 'route' && route.data ? decodePolyline6(route.data.geometry) : null),
    [mode, route.data],
  )

  const onMapClick = (p: Point) => {
    if (mode === 'closures') setDraft(p)
    else setPoints((list) => (list.length >= MAX_POINTS ? list : [...list, p]))
  }

  const routeError =
    route.error instanceof ApiError ? route.error.message : route.error ? t.common.error : null

  return (
    <section>
      <header className="page-header">
        <h1>{t.roadmap.title}</h1>
        {status.data && (
          <span className={`badge ${status.data.available ? 'badge-ok' : 'badge-off'}`}>
            {status.data.available
              ? t.roadmap.statusOk(status.data.map_date)
              : t.roadmap.statusDown}
          </span>
        )}
      </header>

      <div className="tabs" role="tablist">
        {(
          [
            ['closures', t.roadmap.closuresTab],
            ['route', t.roadmap.routeTab],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={mode === value}
            className={mode === value ? 'tab active' : 'tab'}
            onClick={() => {
              setMode(value)
              setDraft(null)
            }}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="map-layout">
        <MapView
          circles={circles}
          markers={markers}
          line={line}
          fitLine
          onClick={onMapClick}
          height="calc(100vh - 210px)"
        />
        <aside className="map-side">
          {mode === 'closures' ? (
            <>
              {draft ? (
                <ClosureForm
                  center={draft}
                  radius={radius}
                  onRadius={setRadius}
                  onCancel={() => setDraft(null)}
                  onSaved={() => {
                    setDraft(null)
                    refresh()
                  }}
                />
              ) : (
                <p className="hint">{t.roadmap.clickToClose}</p>
              )}
              <div className="card side-card">
                <div className="segmented compact">
                  {(['active', 'past'] as const).map((s) => (
                    <label key={s} className={listState === s ? 'selected' : ''}>
                      <input
                        type="radio"
                        name="closure-list"
                        checked={listState === s}
                        onChange={() => setListState(s)}
                      />
                      {s === 'active' ? t.roadmap.active : t.roadmap.past}
                    </label>
                  ))}
                </div>
                <ClosureList state={listState} onEnd={(c) => end.mutate(c)} />
              </div>
            </>
          ) : (
            <RouteChecker
              points={points}
              result={points.length >= 2 ? (route.data ?? null) : null}
              busy={route.isFetching}
              error={points.length >= 2 ? routeError : null}
              onRemove={(i) => setPoints((list) => list.filter((_, j) => j !== i))}
              onClear={() => setPoints([])}
            />
          )}
        </aside>
      </div>
    </section>
  )
}
