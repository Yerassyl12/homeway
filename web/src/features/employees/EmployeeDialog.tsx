import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import type { LocationValue } from '../../api/geo'
import { LocationInput } from '../../components/LocationInput'
import { formatPhoneInput, isCompletePhone, prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import { allVenues } from '../venues/api'
import { createEmployee, updateEmployee, type Employee } from './api'

/** Карточка сотрудника. Заведение выбирается только при создании (перевода нет). */
export function EmployeeDialog({
  employee,
  defaultVenueId,
  onSaved,
  onCancel,
}: {
  employee: Employee | null
  defaultVenueId: string
  onSaved: () => void
  onCancel: () => void
}) {
  const [venueId, setVenueId] = useState(employee?.venue_id ?? defaultVenueId)
  const [fullName, setFullName] = useState(employee?.full_name ?? '')
  const [phone, setPhone] = useState(employee ? prettyPhone(employee.phone) : '')
  const [position, setPosition] = useState(employee?.position ?? '')
  const [home, setHome] = useState<LocationValue | null>(
    employee
      ? { point: employee.home, source: employee.location_source, link: employee.source_link }
      : null,
  )
  const [note, setNote] = useState(employee?.home_note ?? '')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const venues = useQuery({ queryKey: ['all-venues'], queryFn: allVenues, enabled: !employee })

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!home) return
    setError(null)
    setBusy(true)
    try {
      const body = {
        full_name: fullName,
        phone,
        position: position.trim() || null,
        home,
        home_note: note.trim() || null,
      }
      if (employee) await updateEmployee(employee.id, body)
      else await createEmployee(venueId, body)
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="emp-title">
      <form className="card modal modal-wide" onSubmit={onSubmit} noValidate>
        <h2 id="emp-title">{employee ? t.employees.edit : t.employees.create}</h2>
        <div className="form-grid">
          {employee ? (
            <p className="span-2 muted">
              {t.employees.venue}: <strong>{employee.venue_name}</strong>
            </p>
          ) : (
            <label className="field span-2">
              <span>{t.employees.venue}</span>
              <select value={venueId} onChange={(e) => setVenueId(e.target.value)}>
                <option value="">{t.employees.chooseVenue}</option>
                {(venues.data ?? []).map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="field">
            <span>{t.users.name}</span>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} autoFocus />
          </label>
          <label className="field">
            <span>{t.users.phone}</span>
            <input
              type="tel"
              placeholder="+7 (___) ___-__-__"
              value={phone}
              onChange={(e) => setPhone((prev) => formatPhoneInput(e.target.value, prev))}
            />
          </label>
          <label className="field span-2">
            <span>{t.employees.position}</span>
            <input
              value={position}
              placeholder={t.employees.positionPlaceholder}
              onChange={(e) => setPosition(e.target.value)}
            />
          </label>
        </div>

        <LocationInput label={t.employees.home} value={home} onChange={setHome} mapHeight={260} />
        <label className="field">
          <span>{t.employees.homeNote}</span>
          <input
            value={note}
            placeholder={t.employees.homeNotePlaceholder}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onCancel}>
            {t.createUser.cancel}
          </button>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={
              busy || !fullName.trim() || !isCompletePhone(phone) || !home || (!employee && !venueId)
            }
          >
            {t.common.save}
          </button>
        </div>
      </form>
    </div>
  )
}
