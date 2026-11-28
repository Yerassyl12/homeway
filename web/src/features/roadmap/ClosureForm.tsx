import { useState, type FormEvent } from 'react'
import { ApiError } from '../../api/client'
import type { Point } from '../../api/geo'
import { t } from '../../strings'
import { createClosure, type Until } from './api'

const RADII = [30, 50, 100, 200, 300]

/** Завтрашняя дата в формате для <input type="date">. */
function tomorrow(): string {
  const d = new Date()
  d.setDate(d.getDate() + 1)
  return d.toISOString().slice(0, 10)
}

/** До конца выбранного дня по Алматы (UTC+5): 23:59 местного времени. */
function endOfDayAlmaty(date: string): string {
  return new Date(`${date}T23:59:00+05:00`).toISOString()
}

export function ClosureForm({
  center,
  radius,
  onRadius,
  onSaved,
  onCancel,
}: {
  center: Point
  radius: number
  onRadius: (radius: number) => void
  onSaved: () => void
  onCancel: () => void
}) {
  const [reason, setReason] = useState('')
  const [until, setUntil] = useState<Until>('morning')
  const [date, setDate] = useState(tomorrow())
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await createClosure({
        center,
        radius_m: radius,
        reason,
        until,
        ends_at: until === 'date' ? endOfDayAlmaty(date) : null,
      })
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card side-card" onSubmit={onSubmit} aria-label={t.roadmap.newClosure}>
      <h3>{t.roadmap.newClosure}</h3>
      <p className="muted small">
        {center.lat.toFixed(5)}, {center.lon.toFixed(5)}
      </p>
      <label className="field">
        <span>{t.roadmap.radius}</span>
        <select value={radius} onChange={(e) => onRadius(Number(e.target.value))}>
          {RADII.map((r) => (
            <option key={r} value={r}>
              {r} м
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>{t.roadmap.reason}</span>
        <input
          value={reason}
          placeholder={t.roadmap.reasonPlaceholder}
          onChange={(e) => setReason(e.target.value)}
          autoFocus
        />
      </label>
      <fieldset className="segmented">
        <legend>{t.roadmap.until}</legend>
        {(
          [
            ['morning', t.roadmap.untilMorning],
            ['date', t.roadmap.untilDate],
            ['forever', t.roadmap.untilForever],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className={until === value ? 'selected' : ''}>
            <input
              type="radio"
              name="until"
              value={value}
              checked={until === value}
              onChange={() => setUntil(value)}
            />
            {label}
          </label>
        ))}
      </fieldset>
      {until === 'date' && (
        <label className="field">
          <span>{t.roadmap.untilDateLabel}</span>
          <input type="date" value={date} min={tomorrow()} onChange={(e) => setDate(e.target.value)} />
        </label>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="modal-actions">
        <button type="button" className="btn" onClick={onCancel}>
          {t.roadmap.cancel}
        </button>
        <button type="submit" className="btn btn-primary" disabled={busy || !reason.trim()}>
          {t.roadmap.save}
        </button>
      </div>
    </form>
  )
}
