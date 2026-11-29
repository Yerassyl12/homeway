import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { t } from '../../strings'
import { listEmployees } from '../employees/api'
import {
  addItem,
  answerFor,
  cancelItem,
  updateItem,
  venueShift,
  type VenueShift,
} from './api'

/** Заявка заведения глазами админа компании: без сроков, поздние записи помечены. */
export function VenueShiftDialog({
  venueId,
  date,
  onClose,
}: {
  venueId: string
  date: string
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const shift = useQuery({ queryKey: ['venue-shift', venueId, date], queryFn: () => venueShift(venueId, date) })
  const staff = useQuery({
    queryKey: ['employees', { venueId, q: '', active: 'true', offset: 0 }],
    queryFn: () => listEmployees({ venueId, q: '', active: 'true', offset: 0 }),
  })
  const [people, setPeople] = useState('')
  const [employeeId, setEmployeeId] = useState('')
  const [time, setTime] = useState('01:00')
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<VenueShift>) {
    setError(null)
    try {
      queryClient.setQueryData(['venue-shift', venueId, date], await action())
      void queryClient.invalidateQueries({ queryKey: ['shift-summary'] })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    }
  }

  const data = shift.data
  const selectedIds = new Set(data?.items.map((i) => i.employee_id))
  const available = (staff.data?.items ?? []).filter((e) => !selectedIds.has(e.id))
  const count = Number(people || data?.expected_people || 0)

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="vs-title">
      <div className="card modal modal-wide">
        <h2 id="vs-title">{t.shift.dialogTitle(data?.venue_name ?? '')}</h2>
        {shift.isPending && <p className="muted">{t.common.loading}</p>}
        {data && (
          <>
            <h3>{t.shift.answerFor}</h3>
            <div className="inline-field">
              <label className="field">
                <span>{t.shift.people}</span>
                <input
                  type="number"
                  min={1}
                  max={200}
                  value={people || (data.expected_people ?? '')}
                  onChange={(e) => setPeople(e.target.value)}
                />
              </label>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!count}
                onClick={() => void run(() => answerFor(venueId, date, true, count))}
              >
                {t.shift.yes}
              </button>
              <button type="button" className="btn" onClick={() => void run(() => answerFor(venueId, date, false, null))}>
                {t.shift.no}
              </button>
            </div>

            <h3>
              {t.shift.list} ({data.items.length})
            </h3>
            <div className="inline-field">
              <select aria-label={t.shift.chooseEmployee} value={employeeId} onChange={(e) => setEmployeeId(e.target.value)}>
                <option value="">{t.shift.chooseEmployee}</option>
                {available.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.full_name}
                  </option>
                ))}
              </select>
              <select aria-label={t.shift.time} value={time} onChange={(e) => setTime(e.target.value)}>
                {data.quick_times.map((q) => (
                  <option key={q}>{q}</option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!employeeId}
                onClick={() =>
                  void run(() => addItem(venueId, date, employeeId, { exit_time: time })).then(() => setEmployeeId(''))
                }
              >
                {t.shift.add}
              </button>
            </div>
            {data.items.length === 0 ? (
              <p className="muted">{t.shift.noOne}</p>
            ) : (
              <table className="table">
                <tbody>
                  {data.items.map((i) => (
                    <tr key={i.id}>
                      <td>
                        {i.full_name}
                        <div className="muted small">
                          {[i.position, i.override ? t.shift.otherAddress : null, i.added_late ? t.shift.lateMark : null]
                            .filter(Boolean)
                            .join(' · ')}
                        </div>
                      </td>
                      <td>
                        <select
                          aria-label={`${t.shift.time}: ${i.full_name}`}
                          value={i.exit_time}
                          onChange={(e) => void run(() => updateItem(i.id, { exit_time: e.target.value }))}
                        >
                          {[...new Set([i.exit_time, ...data.quick_times])].map((q) => (
                            <option key={q}>{q}</option>
                          ))}
                        </select>
                      </td>
                      <td className="actions">
                        <button type="button" className="btn btn-small btn-danger" onClick={() => void run(() => cancelItem(i.id))}>
                          {t.shift.remove}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onClose}>
            {t.shift.close}
          </button>
        </div>
      </div>
    </div>
  )
}
