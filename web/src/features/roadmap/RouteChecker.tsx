import type { Point } from '../../api/geo'
import { t } from '../../strings'
import type { RouteResult } from './api'
import { formatDistance, formatDuration } from './geometry'

/** Панель «Проверить маршрут»: точки по порядку, итог и отрезки. */
export function RouteChecker({
  points,
  result,
  busy,
  error,
  onRemove,
  onClear,
}: {
  points: Point[]
  result: RouteResult | null
  busy: boolean
  error: string | null
  onRemove: (index: number) => void
  onClear: () => void
}) {
  return (
    <div className="card side-card">
      <h3>{t.roadmap.routeTab}</h3>
      <p className="muted small">{t.roadmap.routeHint}</p>
      {points.length > 0 && (
        <ol className="route-points">
          {points.map((p, i) => (
            <li key={`${p.lat},${p.lon},${i}`}>
              <span className="map-label-marker inline">{String.fromCharCode(65 + i)}</span>
              <span className="muted small">
                {p.lat.toFixed(5)}, {p.lon.toFixed(5)}
              </span>
              <button type="button" className="btn btn-small" onClick={() => onRemove(i)}>
                {t.roadmap.removePoint}
              </button>
            </li>
          ))}
        </ol>
      )}
      {busy && <p className="muted">{t.roadmap.calculating}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {result && !busy && (
        <div className="route-result" aria-live="polite">
          <p>
            <strong>
              {t.roadmap.total}: {formatDuration(result.duration_s)} ·{' '}
              {formatDistance(result.distance_m)}
            </strong>
          </p>
          {result.legs.length > 1 && (
            <ul className="legs">
              {result.legs.map((leg, i) => (
                <li key={i}>
                  {String.fromCharCode(65 + i)} → {String.fromCharCode(66 + i)}:{' '}
                  {formatDuration(leg.duration_s)} · {formatDistance(leg.distance_m)}
                </li>
              ))}
            </ul>
          )}
          <p className="muted small">{t.roadmap.considered(result.closures_considered)}</p>
        </div>
      )}
      {points.length > 0 && (
        <button type="button" className="btn" onClick={onClear}>
          {t.roadmap.clearRoute}
        </button>
      )}
    </div>
  )
}
