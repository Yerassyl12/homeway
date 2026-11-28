import { useState } from 'react'
import { ApiError } from '../api/client'
import { parseLocation, type LocationValue } from '../api/geo'
import { t } from '../strings'
import { MapPicker } from './MapPicker'

interface Props {
  value: LocationValue | null
  onChange: (value: LocationValue) => void
  label: string
  mapHeight?: number
}

/**
 * «Ссылка 2GIS или координаты» + карта. Вставили ссылку → сервер нашёл точку → она на карте.
 * Точку можно поправить: перетащить маркер или кликнуть по карте (тогда источник — map_pin).
 */
export function LocationInput({ value, onChange, label, mapHeight }: Props) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [approximate, setApproximate] = useState(false)
  const [busy, setBusy] = useState(false)

  async function find(raw: string) {
    if (!raw.trim()) return
    setBusy(true)
    setError(null)
    try {
      const found = await parseLocation(raw)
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
      {approximate && value?.source === '2gis_link' && (
        <p className="warn">{t.location.approximate}</p>
      )}
      <MapPicker
        point={value?.point ?? null}
        height={mapHeight}
        label={label}
        onChange={(point) => {
          setApproximate(false)
          onChange({ point, source: 'map_pin', link: null })
        }}
      />
      <p className="hint small">
        {value ? t.location.sourceHint[value.source] : t.location.emptyHint}
      </p>
    </div>
  )
}
