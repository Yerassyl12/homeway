import { useState } from 'react'
import { ApiError } from '../api/client'
import {
  isLinkOrCoords,
  parseLocation,
  searchAddress,
  type AddressHit,
  type LocationValue,
} from '../api/geo'
import { t } from '../strings'
import { MapPicker } from './MapPicker'

interface Props {
  value: LocationValue | null
  onChange: (value: LocationValue) => void
  label: string
  mapHeight?: number
}

/**
 * Три способа: написать адрес («Панфилова 26») → выбрать вариант; вставить ссылку 2GIS
 * или координаты; кликнуть по карте. Найденная точка — на карте.
 * Точку можно поправить: перетащить маркер или кликнуть по карте (тогда источник — map_pin).
 */
export function LocationInput({ value, onChange, label, mapHeight }: Props) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [approximate, setApproximate] = useState(false)
  const [busy, setBusy] = useState(false)
  const [hits, setHits] = useState<AddressHit[]>([])
  const [streetOnly, setStreetOnly] = useState(false)

  function choose(hit: AddressHit) {
    setHits([])
    setApproximate(false)
    setStreetOnly(!hit.exact)
    onChange({ point: { lat: hit.lat, lon: hit.lon }, source: 'address', link: null })
  }

  async function find(raw: string) {
    if (!raw.trim()) return
    setBusy(true)
    setError(null)
    setHits([])
    try {
      if (!isLinkOrCoords(raw)) {
        const found = await searchAddress(raw)
        if (found.length === 0) setError(t.location.notFound)
        else if (found.length === 1) choose(found[0])
        else setHits(found)
        return
      }
      const found = await parseLocation(raw)
      setStreetOnly(false)
      setApproximate(found.approximate)
      onChange({
        point: { lat: found.lat, lon: found.lon },
        source: found.source,
        link: found.link,
      })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="location-input">
      <label className="field">
        <span>{label}</span>
        <div className="inline-field">
          <input
            value={text}
            placeholder={t.location.placeholder}
            onChange={(e) => setText(e.target.value)}
            onPaste={(e) => {
              const pasted = e.clipboardData.getData('text')
              if (pasted) {
                e.preventDefault()
                setText(pasted)
                void find(pasted)
              }
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                void find(text)
              }
            }}
          />
          <button type="button" className="btn" disabled={busy || !text.trim()} onClick={() => void find(text)}>
            {busy ? t.location.finding : t.location.find}
          </button>
        </div>
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {hits.length > 0 && (
        <ul className="address-hits" aria-label={t.location.choose}>
          {hits.map((hit) => (
            <li key={`${hit.label}-${hit.lat}`}>
              <button type="button" className="btn btn-small" onClick={() => choose(hit)}>
                {hit.label}
              </button>
              {!hit.exact && <span className="muted small"> {t.location.streetOnlyShort}</span>}
            </li>
          ))}
        </ul>
      )}
      {streetOnly && value?.source === 'address' && <p className="warn">{t.location.streetOnly}</p>}
      {approximate && value?.source === '2gis_link' && (
        <p className="warn">{t.location.approximate}</p>
      )}
      <MapPicker
        point={value?.point ?? null}
        height={mapHeight}
        label={label}
        onChange={(point) => {
          setApproximate(false)
          setStreetOnly(false)
          onChange({ point, source: 'map_pin', link: null })
        }}
      />
      <p className="hint small">
        {value ? t.location.sourceHint[value.source] : t.location.emptyHint}
      </p>
    </div>
  )
}
