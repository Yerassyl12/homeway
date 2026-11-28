import type { Point } from '../../api/geo'

/** Polyline6 (формат линий Valhalla) → [[lon, lat], …] для карты. */
export function decodePolyline6(encoded: string): [number, number][] {
  const coords: [number, number][] = []
  let index = 0
  let lat = 0
  let lon = 0
  while (index < encoded.length) {
    for (let axis = 0; axis < 2; axis++) {
      let shift = 0
      let result = 0
      let byte: number
      do {
        byte = encoded.charCodeAt(index++) - 63
        result |= (byte & 0x1f) << shift
        shift += 5
      } while (byte >= 0x20)
      const delta = result & 1 ? ~(result >> 1) : result >> 1
      if (axis === 0) lat += delta
      else lon += delta
    }
    coords.push([lon / 1e6, lat / 1e6])
  }
  return coords
}

/** Круг радиусом radiusM вокруг точки — кольцо [[lon, lat], …] (как ST_Buffer на сервере). */
export function circleRing(center: Point, radiusM: number, segments = 32): [number, number][] {
  const ring: [number, number][] = []
  const dLat = radiusM / 111_320
  const dLon = radiusM / (111_320 * Math.cos((center.lat * Math.PI) / 180))
  for (let i = 0; i <= segments; i++) {
    const a = (2 * Math.PI * i) / segments
    ring.push([center.lon + dLon * Math.sin(a), center.lat + dLat * Math.cos(a)])
  }
  return ring
}

export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} мин`
  return `${Math.floor(minutes / 60)} ч ${minutes % 60} мин`
}

export function formatDistance(meters: number): string {
  return meters < 1000 ? `${meters} м` : `${(Math.round(meters / 100) / 10).toFixed(1).replace('.', ',')} км`
}
