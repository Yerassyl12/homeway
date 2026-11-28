import { useEffect, useRef } from 'react'
import { Map as MapLibreMap, Marker, NavigationControl, setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { ALMATY, type Point } from '../api/geo'

// Vite перекладывает библиотеку при сборке, и она теряет путь к своему фоновому обработчику.
setWorkerUrl(workerUrl)

/** Бесплатная карта OpenStreetMap без ключа; можно заменить через .env. */
const STYLE_URL =
  import.meta.env.VITE_MAP_STYLE_URL ?? 'https://tiles.openfreemap.org/styles/liberty'

interface Props {
  point: Point | null
  /** Если задано — точку можно поставить кликом и перетащить. */
  onChange?: (point: Point) => void
  height?: number
  label?: string
}

/**
 * Карта с одной точкой. Обёртка над maplibre-gl без React-библиотек: карта создаётся
 * один раз, а маркер двигается при смене `point`.
 */
export function MapPicker({ point, onChange, height = 320, label }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const marker = useRef<Marker | null>(null)
  const onChangeRef = useRef(onChange)

  useEffect(() => {
    onChangeRef.current = onChange
  }, [onChange])

  useEffect(() => {
    if (!container.current) return
    const instance = new MapLibreMap({
      container: container.current,
      style: STYLE_URL,
      center: [ALMATY.lon, ALMATY.lat],
      zoom: 11,
      attributionControl: { compact: true },
    })
    instance.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    instance.on('click', (e) => {
      onChangeRef.current?.({ lat: round(e.lngLat.lat), lon: round(e.lngLat.lng) })
    })
    map.current = instance
    return () => {
      marker.current = null
      map.current = null
      instance.remove()
    }
  }, [])

  useEffect(() => {
    const instance = map.current
    if (!instance) return
    if (!point) {
      marker.current?.remove()
      marker.current = null
      return
    }
    if (!marker.current) {
      const m = new Marker({ color: '#1f6feb', draggable: Boolean(onChangeRef.current) })
      m.on('dragend', () => {
        const { lat, lng } = m.getLngLat()
        onChangeRef.current?.({ lat: round(lat), lon: round(lng) })
      })
      marker.current = m.setLngLat([point.lon, point.lat]).addTo(instance)
      instance.jumpTo({ center: [point.lon, point.lat], zoom: 16 })
      return
    }
    marker.current.setLngLat([point.lon, point.lat])
    if (!instance.getBounds().contains([point.lon, point.lat])) {
      instance.easeTo({ center: [point.lon, point.lat] })
    }
  }, [point])

  return (
    <div
      ref={container}
      className="map"
      style={{ height }}
      role="application"
      aria-label={label ?? 'Карта'}
    />
  )
}

/** 6 знаков после запятой ≈ 10 см — точнее не нужно. */
function round(value: number): number {
  return Math.round(value * 1e6) / 1e6
}
