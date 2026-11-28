import { useEffect, useRef, useState } from 'react'
import {
  LngLatBounds,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  type GeoJSONSource,
} from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import type { FeatureCollection } from 'geojson'
import { ALMATY, type Point } from '../api/geo'
import { MAP_STYLE_URL } from './mapStyle'

export interface MapMarker {
  id: string
  point: Point
  label?: string
  color?: string
}

export interface MapCircle {
  id: string
  ring: [number, number][]
  /** Пунктир — черновик (ещё не сохранён). */
  draft?: boolean
}

interface Props {
  markers?: MapMarker[]
  circles?: MapCircle[]
  /** Линия маршрута: [[lon, lat], …]. */
  line?: [number, number][] | null
  onClick?: (point: Point) => void
  height?: number | string
  /** Подогнать вид под линию маршрута, когда она меняется. */
  fitLine?: boolean
}

type Features = FeatureCollection

function circlesData(circles: MapCircle[]): Features {
  return {
    type: 'FeatureCollection',
    features: circles.map((c) => ({
      type: 'Feature',
      properties: { id: c.id, draft: Boolean(c.draft) },
      geometry: { type: 'Polygon', coordinates: [c.ring] },
    })),
  }
}

function lineData(line: [number, number][] | null | undefined): Features {
  return {
    type: 'FeatureCollection',
    features: line?.length
      ? [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: line } }]
      : [],
  }
}

/**
 * Карта с несколькими слоями: маркеры (с подписью), круги перекрытий, линия маршрута.
 * Для одной перетаскиваемой точки — MapPicker.
 */
export function MapView({ markers = [], circles = [], line, onClick, height = 560, fitLine }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const markerRefs = useRef(new Map<string, Marker>())
  const onClickRef = useRef(onClick)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    onClickRef.current = onClick
  }, [onClick])

  useEffect(() => {
    if (!container.current) return
    const instance = new MapLibreMap({
      container: container.current,
      style: MAP_STYLE_URL,
      center: [ALMATY.lon, ALMATY.lat],
      zoom: 11.5,
      attributionControl: { compact: true },
    })
    instance.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    instance.on('click', (e) => {
      onClickRef.current?.({
        lat: Math.round(e.lngLat.lat * 1e6) / 1e6,
        lon: Math.round(e.lngLat.lng * 1e6) / 1e6,
      })
    })
    instance.on('load', () => {
      instance.addSource('route', { type: 'geojson', data: lineData(null) })
      instance.addLayer({
        id: 'route-line',
        type: 'line',
        source: 'route',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#1f6feb', 'line-width': 5, 'line-opacity': 0.85 },
      })
      instance.addSource('closures', { type: 'geojson', data: circlesData([]) })
      instance.addLayer({
        id: 'closures-fill',
        type: 'fill',
        source: 'closures',
        paint: { 'fill-color': '#d1242f', 'fill-opacity': 0.25 },
      })
      instance.addLayer({
        id: 'closures-outline',
        type: 'line',
        source: 'closures',
        paint: {
          'line-color': '#d1242f',
          'line-width': 2,
          'line-dasharray': ['case', ['get', 'draft'], ['literal', [2, 2]], ['literal', [1, 0]]],
        },
      })
      setLoaded(true)
    })
    map.current = instance
    const refs = markerRefs.current
    return () => {
      refs.forEach((m) => m.remove())
      refs.clear()
      map.current = null
      instance.remove()
    }
  }, [])

  useEffect(() => {
    if (!loaded) return
    ;(map.current?.getSource('closures') as GeoJSONSource | undefined)?.setData(circlesData(circles))
  }, [circles, loaded])

  useEffect(() => {
    if (!loaded) return
    ;(map.current?.getSource('route') as GeoJSONSource | undefined)?.setData(lineData(line))
    if (fitLine && line && line.length > 1 && map.current) {
      const bounds = line.reduce(
        (b, c) => b.extend(c),
        new LngLatBounds(line[0], line[0]),
      )
      map.current.fitBounds(bounds, { padding: 60, maxZoom: 16, duration: 400 })
    }
  }, [line, loaded, fitLine])

  useEffect(() => {
    const instance = map.current
    if (!instance) return
    const refs = markerRefs.current
    const wanted = new Set(markers.map((m) => m.id))
    for (const [id, marker] of refs) {
      if (!wanted.has(id)) {
        marker.remove()
        refs.delete(id)
      }
    }
    for (const m of markers) {
      refs.get(m.id)?.remove()
      const element = document.createElement('div')
      element.className = 'map-label-marker'
      element.style.background = m.color ?? '#1f6feb'
      element.textContent = m.label ?? ''
      refs.set(m.id, new Marker({ element }).setLngLat([m.point.lon, m.point.lat]).addTo(instance))
    }
  }, [markers])

  return (
    <div ref={container} className="map" style={{ height }} role="application" aria-label="Карта" />
  )
}
