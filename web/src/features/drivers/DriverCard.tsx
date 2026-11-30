import { useEffect, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import type { LocationValue } from '../../api/geo'
import { LocationInput } from '../../components/LocationInput'
import { prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import { allVenues } from '../venues/api'
import { deleteAssignment, getAssignment, putAssignment, putProfile, putVehicle, putVehiclePhoto, vehiclePhoto, type Driver } from './api'

/** Фото с авторизацией: грузим как blob и показываем через object URL. */
function VehiclePhoto({ vehicleId, version }: { vehicleId: string; version: string }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    let objectUrl: string | null = null
    let cancelled = false
    vehiclePhoto(vehicleId).then(
      (blob) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      },
      () => undefined,
    )
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [vehicleId, version])
  return url ? <img className="vehicle-photo" src={url} alt={t.drivers.photo} /> : null
}

/** Карточка водителя: дом, закреплённые заведения, машина и её фото. */
export function DriverCard({
  driver: initial,
  onChanged,
  onClose,
}: {
  driver: Driver
  onChanged: () => void
  onClose: () => void
}) {
  const [driver, setDriver] = useState(initial)
  const [home, setHome] = useState<LocationValue | null>(
    initial.home
      ? {
          point: initial.home,
          source: initial.location_source ?? 'coordinates',
          link: initial.source_link,
        }
      : null,
  )
  const [homeNote, setHomeNote] = useState(initial.home_note ?? '')
  const [notes, setNotes] = useState(initial.notes ?? '')
  const [preferred, setPreferred] = useState(initial.preferred_venues.map((v) => v.id))
  const [plate, setPlate] = useState(initial.vehicle?.plate_display ?? '')
  const [makeModel, setMakeModel] = useState(initial.vehicle?.make_model ?? '')
  const [color, setColor] = useState(initial.vehicle?.color ?? '')
  const [seats, setSeats] = useState<4 | 6>(initial.vehicle?.seats ?? 4)
  const [error, setError] = useState<string | null>(null)
  const [photoError, setPhotoError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState(false)

  const venues = useQuery({ queryKey: ['all-venues'], queryFn: allVenues })

  const assignment = useQuery({
    queryKey: ['assignment', driver.id],
    queryFn: () => getAssignment(driver.id),
  })
  // null — админ ещё не трогал: показываем то, что на сервере.
  const [pinEdit, setPinEdit] = useState<{ on: boolean; trips: string } | null>(null)
  const pin = pinEdit ?? {
    on: assignment.data?.assigned ?? false,
    trips: String(assignment.data?.daily_trips ?? ''),
  }
  const pinEmpty = pin.on && preferred.length === 0 && !pin.trips

  const vehicleTouched = Boolean(plate.trim() || makeModel.trim() || color.trim())
  const vehicleComplete = Boolean(plate.trim() && makeModel.trim() && color.trim())

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setSaved(false)
    setBusy(true)
    try {
      let next = await putProfile(driver.id, {
        home,
        home_note: homeNote.trim() || null,
        notes: notes.trim() || null,
        preferred_venue_ids: preferred,
      })
      if (vehicleComplete) {
        next = await putVehicle(driver.id, { plate, make_model: makeModel, color, seats })
        setPlate(next.vehicle?.plate_display ?? plate)
      }
      if (pin.on) {
        await putAssignment(driver.id, {
          venue_ids: preferred,
          daily_trips: pin.trips ? Number(pin.trips) : null,
        })
      } else if (assignment.data?.assigned) {
        await deleteAssignment(driver.id)
      }
      setPinEdit(null)
      void assignment.refetch()
      setDriver(next)
      setSaved(true)
      onChanged()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  async function onPhoto(file: File | undefined) {
    if (!file) return
    setPhotoError(null)
    try {
      setDriver(await putVehiclePhoto(driver.id, file))
      onChanged()
    } catch (e) {
      setPhotoError(e instanceof ApiError ? e.message : t.common.error)
    }
  }

  const venueOptions = [
    ...(venues.data ?? []),
    ...initial.preferred_venues.filter((p) => !venues.data?.some((v) => v.id === p.id)),
  ]

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="driver-title">
      <form className="card modal modal-wide" onSubmit={onSubmit} noValidate>
        <header>
          <h2 id="driver-title">{driver.full_name}</h2>
          <p className="muted small">{prettyPhone(driver.phone)}</p>
        </header>

        <h3>{t.drivers.homeSection}</h3>
        <LocationInput label={t.drivers.home} value={home} onChange={setHome} mapHeight={240} />
        <label className="field">
          <span>{t.drivers.homeNote}</span>
          <input value={homeNote} onChange={(e) => setHomeNote(e.target.value)} />
        </label>

        <fieldset className="checklist">
          <legend>{t.drivers.preferred}</legend>
          {venueOptions.length === 0 && <p className="muted small">{t.venues.empty}</p>}
          {venueOptions.map((v) => (
            <label key={v.id} className="checkbox">
              <input
                type="checkbox"
                checked={preferred.includes(v.id)}
                onChange={() =>
                  setPreferred((ids) =>
                    ids.includes(v.id) ? ids.filter((x) => x !== v.id) : [...ids, v.id],
                  )
                }
              />
              {v.name}
            </label>
          ))}
        </fieldset>

        <div className="pin-box">
          <label className="checkbox">
            <input
              type="checkbox"
              checked={pin.on}
              disabled={!assignment.data}
              onChange={(e) => setPinEdit({ ...pin, on: e.target.checked })}
            />
            {t.drivers.pin}
          </label>
          <p className="hint small">{t.drivers.pinHint}</p>
          {pin.on && (
            <label className="field">
              <span>{t.drivers.dailyTrips}</span>
              <select
                value={pin.trips}
                onChange={(e) => setPinEdit({ ...pin, trips: e.target.value })}
              >
                <option value="">{t.drivers.anyTrips}</option>
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
          )}
          {pinEmpty && <p className="warn">{t.drivers.pinEmpty}</p>}
        </div>

        <h3>{t.drivers.vehicleSection}</h3>
        <div className="form-grid">
          <label className="field">
            <span>{t.drivers.plate}</span>
            <input value={plate} placeholder="123 ABC 02" onChange={(e) => setPlate(e.target.value)} />
          </label>
          <label className="field">
            <span>{t.drivers.seats}</span>
            <select value={seats} onChange={(e) => setSeats(Number(e.target.value) as 4 | 6)}>
              <option value={4}>{t.drivers.seats4}</option>
              <option value={6}>{t.drivers.seats6}</option>
            </select>
          </label>
          <label className="field">
            <span>{t.drivers.makeModel}</span>
            <input
              value={makeModel}
              placeholder="Toyota Camry"
              onChange={(e) => setMakeModel(e.target.value)}
            />
          </label>
          <label className="field">
            <span>{t.drivers.color}</span>
            <input value={color} placeholder="белый" onChange={(e) => setColor(e.target.value)} />
          </label>
        </div>
        {vehicleTouched && !vehicleComplete && <p className="warn">{t.drivers.vehicleIncomplete}</p>}

        <div className="photo-row">
          {driver.vehicle?.has_photo && (
            <VehiclePhoto vehicleId={driver.vehicle.id} version={driver.vehicle.updated_at} />
          )}
          <div className="field">
            <label htmlFor="vehicle-photo">
              {driver.vehicle?.has_photo ? t.drivers.replacePhoto : t.drivers.uploadPhoto}
            </label>
            <input
              id="vehicle-photo"
              type="file"
              accept="image/jpeg,image/png,image/webp,image/heic,.heic"
              disabled={!driver.vehicle}
              onChange={(e) => void onPhoto(e.target.files?.[0])}
            />
            {!driver.vehicle && <span className="hint small">{t.drivers.photoNeedsVehicle}</span>}
          </div>
        </div>
        {photoError && (
          <p className="error" role="alert">
            {photoError}
          </p>
        )}

        <label className="field">
          <span>{t.drivers.notes}</span>
          <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {saved && <p className="ok">{t.drivers.saved}</p>}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onClose}>
            {t.drivers.close}
          </button>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || pinEmpty || (vehicleTouched && !vehicleComplete)}
          >
            {t.common.save}
          </button>
        </div>
      </form>
    </div>
  )
}
