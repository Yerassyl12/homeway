import { useEffect, useRef, useState } from 'react'
import { Map as MapLibreMap, NavigationControl, Popup, type GeoJSONSource, type MapGeoJSONFeature } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import type { FeatureCollection } from 'geojson'
import { ALMATY } from '../../api/geo'
import { MAP_STYLE_URL } from '../../components/mapStyle'
import { popupContent, type DriverInfo } from './positions'

const FONT = ['Noto Sans Bold']
const MAX_ZOOM = 18

function data(drivers: DriverInfo[]): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: drivers.map((d) => ({
      type: 'Feature',
      properties: { id: d.id, name: d.name, color: d.color },
      geometry: { type: 'Point', coordinates: [d.lon, d.lat] },
    })),
  }
}

/**
 * Водители на карте: метка + имя под ней. Нажали на метку — окошко со статусом.
 * Рядом много водителей — один кружок с числом; нажали — карта приближается, а если они
 * стоят в одной точке (приближение не разделит) — список этих водителей.
 */
export function DriversMap({ drivers, height = 560 }: { drivers: DriverInfo[]; height?: number }) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const byId = useRef(new Map<string, DriverInfo>())
  const fitted = useRef(false)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    if (!container.current) return
    const instance = new MapLibreMap({
      container: container.current,
      style: MAP_STYLE_URL,
      center: [ALMATY.lon, ALMATY.lat],
      zoom: 11.5,
      maxZoom: MAX_ZOOM,
      attributionControl: { compact: true },
    })
    instance.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    const popup = new Popup({ closeButton: true, maxWidth: '280px', offset: 14 })
    const show = (at: [number, number], list: DriverInfo[]) =>
      popup.setLngLat(at).setDOMContent(popupContent(list)).addTo(instance)

    instance.on('load', () => {
      instance.addSource('drivers', { type: 'geojson', data: data([]), cluster: true, clusterRadius: 40, clusterMaxZoom: MAX_ZOOM - 1 })
      instance.addLayer({
        id: 'clusters',
        type: 'circle',
        source: 'drivers',
        filter: ['has', 'point_count'],
        paint: {
          'circle-color': '#1f6feb',
          'circle-radius': ['step', ['get', 'point_count'], 16, 5, 20, 15, 26],
          'circle-stroke-color': '#fff',
          'circle-stroke-width': 3,
        },
      })
      instance.addLayer({
        id: 'cluster-count',
        type: 'symbol',
        source: 'drivers',
        filter: ['has', 'point_count'],
        layout: { 'text-field': ['get', 'point_count_abbreviated'], 'text-font': FONT, 'text-size': 14 },
        paint: { 'text-color': '#fff' },
      })
      instance.addLayer({
        id: 'driver-pin',
        type: 'circle',
        source: 'drivers',
        filter: ['!', ['has', 'point_count']],
        paint: {
          'circle-color': ['get', 'color'],
          'circle-radius': 9,
          'circle-stroke-color': '#fff',
          'circle-stroke-width': 3,
        },
      })
      instance.addLayer({
        id: 'driver-name',
        type: 'symbol',
        source: 'drivers',
        filter: ['!', ['has', 'point_count']],
        layout: {
          'text-field': ['get', 'name'],
          'text-font': FONT,
          'text-size': 13,
          'text-offset': [0, 1.3],
          'text-anchor': 'top',
          'text-allow-overlap': true,
        },
        paint: { 'text-color': '#1f2328', 'text-halo-color': '#fff', 'text-halo-width': 2 },
      })

      const pointer = (on: boolean) => () => (instance.getCanvas().style.cursor = on ? 'pointer' : '')
      for (const layer of ['clusters', 'driver-pin', 'driver-name']) {
        instance.on('mouseenter', layer, pointer(true))
        instance.on('mouseleave', layer, pointer(false))
      }
      const onDriver = (e: { features?: MapGeoJSONFeature[] }) => {
        const f = e.features?.[0]
        const d = f && byId.current.get(String(f.properties.id))
        if (d) show([d.lon, d.lat], [d])
      }
      instance.on('click', 'driver-pin', onDriver)
      instance.on('click', 'driver-name', onDriver)
      instance.on('click', 'clusters', async (e) => {
        const f = e.features?.[0]
        if (!f || f.geometry.type !== 'Point') return
        const at = f.geometry.coordinates as [number, number]
        const source = instance.getSource('drivers') as GeoJSONSource
        const zoom = await source.getClusterExpansionZoom(Number(f.properties.cluster_id))
        if (zoom <= MAX_ZOOM - 1 && zoom > instance.getZoom()) {
          instance.easeTo({ center: at, zoom })
          return
        }
        const leaves = await source.getClusterLeaves(Number(f.properties.cluster_id), 100, 0)
        const list = leaves.map((l) => byId.current.get(String(l.properties?.id))).filter((d): d is DriverInfo => !!d)
        show(at, list)
      })
      setLoaded(true)
    })
    map.current = instance
    return () => {
      popup.remove()
      map.current = null
      instance.remove()
    }
  }, [])

  useEffect(() => {
    byId.current = new Map(drivers.map((d) => [d.id, d]))
    const instance = map.current
    if (!loaded || !instance) return
    ;(instance.getSource('drivers') as GeoJSONSource | undefined)?.setData(data(drivers))
    // Первый раз — показать всех водителей; дальше вид не дёргаем (админ мог приблизить).
    if (!fitted.current && drivers.length > 0) {
      fitted.current = true
      if (drivers.length === 1) instance.jumpTo({ center: [drivers[0].lon, drivers[0].lat], zoom: 14 })
      else {
        const lons = drivers.map((d) => d.lon)
        const lats = drivers.map((d) => d.lat)
        instance.fitBounds(
          [
            [Math.min(...lons), Math.min(...lats)],
            [Math.max(...lons), Math.max(...lats)],
          ],
          { padding: 60, maxZoom: 15, duration: 0 },
        )
      }
    }
  }, [drivers, loaded])

  return <div ref={container} className="map" style={{ height }} role="application" aria-label="Карта водителей" />
}
