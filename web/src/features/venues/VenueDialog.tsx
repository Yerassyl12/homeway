import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import type { LocationValue } from '../../api/geo'
import { LocationInput } from '../../components/LocationInput'
import { prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import {
  createVenue,
  listVenueAdmins,
  setVenueAdmins,
  updateVenue,
  type Venue,
  type VenueKind,
} from './api'

const POINT_ERRORS = new Set(['point_outside_service_area', 'location_not_found'])

/** Создание и изменение заведения: поля, точка забора на карте, админы. */
export function VenueDialog({
  venue,
  onSaved,
  onCancel,
}: {
  venue: Venue | null
  onSaved: () => void
  onCancel: () => void
}) {
  const [name, setName] = useState(venue?.name ?? '')
  const [kind, setKind] = useState<VenueKind>(venue?.kind ?? 'restaurant')
  const [address, setAddress] = useState(venue?.address_text ?? '')
  const [note, setNote] = useState(venue?.pickup_note ?? '')
  const [pickup, setPickup] = useState<LocationValue | null>(
    venue ? { point: venue.pickup, source: 'coordinates' } : null,
  )
  const [adminIds, setAdminIds] = useState<string[]>(venue?.admins.map((a) => a.id) ?? [])
  const [error, setError] = useState<{ text: string; point: boolean } | null>(null)
  const [busy, setBusy] = useState(false)

  const admins = useQuery({ queryKey: ['venue-admin-users'], queryFn: listVenueAdmins })

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!pickup) return
    setError(null)
    setBusy(true)
    try {
      const body = {
        name,
        kind,
        address_text: address,
        pickup: pickup.point,
        pickup_note: note.trim() || null,
      }
      const saved = venue ? await updateVenue(venue.id, body) : await createVenue(body)
      const before = [...(venue?.admins.map((a) => a.id) ?? [])].sort().join()
      if ([...adminIds].sort().join() !== before) await setVenueAdmins(saved.id, adminIds)
      onSaved()
    } catch (e) {
      setError(
        e instanceof ApiError
          ? { text: e.message, point: POINT_ERRORS.has(e.code) }
          : { text: t.common.error, point: false },
      )
    } finally {
      setBusy(false)
    }
  }

  const toggleAdmin = (id: string) =>
    setAdminIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]))

  // Админы, назначенные раньше, но уже не активные, тоже видны — чтобы их можно было снять.
  const options = [
    ...(admins.data ?? []).map((u) => ({ id: u.id, full_name: u.full_name, phone: u.phone })),
    ...(venue?.admins ?? []).filter((a) => !admins.data?.some((u) => u.id === a.id)),
  ]

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="venue-title">
      <form className="card modal modal-wide" onSubmit={onSubmit} noValidate>
        <h2 id="venue-title">{venue ? t.venues.edit : t.venues.create}</h2>
        <div className="form-grid">
          <label className="field">
            <span>{t.venues.name}</span>
            <input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
          </label>
          <label className="field">
            <span>{t.venues.kind}</span>
            <select value={kind} onChange={(e) => setKind(e.target.value as VenueKind)}>
              <option value="restaurant">{t.venueKinds.restaurant}</option>
              <option value="mall">{t.venueKinds.mall}</option>
              <option value="other">{t.venueKinds.other}</option>
            </select>
          </label>
          <label className="field span-2">
            <span>{t.venues.address}</span>
            <input value={address} onChange={(e) => setAddress(e.target.value)} />
          </label>
        </div>

        <LocationInput label={t.venues.pickup} value={pickup} onChange={setPickup} mapHeight={260} />
        {error?.point && (
          <p className="error" role="alert">
            {error.text}
          </p>
        )}
        <label className="field">
          <span>{t.venues.pickupNote}</span>
          <input
            value={note}
            placeholder={t.venues.pickupNotePlaceholder}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>

        <fieldset className="checklist">
          <legend>{t.venues.admins}</legend>
          {options.length === 0 && <p className="muted small">{t.venues.noAdmins}</p>}
          {options.map((u) => (
            <label key={u.id} className="checkbox">
              <input
                type="checkbox"
                checked={adminIds.includes(u.id)}
                onChange={() => toggleAdmin(u.id)}
              />
              {u.full_name} <span className="muted">{prettyPhone(u.phone)}</span>
            </label>
          ))}
        </fieldset>

        {error && !error.point && (
          <p className="error" role="alert">
            {error.text}
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onCancel}>
            {t.createUser.cancel}
          </button>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || !name.trim() || !address.trim() || !pickup}
          >
            {t.common.save}
          </button>
        </div>
      </form>
    </div>
  )
}
