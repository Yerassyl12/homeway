import { api } from './client'

export interface Point {
  lat: number
  lon: number
}

export type LocationSource = '2gis_link' | 'coordinates' | 'map_pin' | 'address'

/** Точка + откуда она взялась (так её хранит сервер). */
export interface LocationValue {
  point: Point
  source: LocationSource
  link?: string | null
}

export interface ParsedLocation extends Point {
  source: LocationSource
  link: string | null
  approximate: boolean
}

export interface AddressHit extends Point {
  label: string
  /** true — найден дом; false — только улица, точку надо подвинуть на дом */
  exact: boolean
}

/** «Панфилова 26» → варианты из нашей базы адресов Алматы. */
export function searchAddress(q: string) {
  return api<AddressHit[]>(`/geo/search?q=${encodeURIComponent(q.trim())}`)
}

/** Ссылка или координаты — разбирает сервер; иначе это написанный адрес. */
export function isLinkOrCoords(text: string): boolean {
  const s = text.trim()
  return /https?:\/\//i.test(s) || /^[-+]?\d{1,3}(\.\d+)?\s*[,;\s]\s*[-+]?\d{1,3}(\.\d+)?$/.test(s)
}

export function parseLocation(text: string) {
  return api<ParsedLocation>('/geo/parse', { method: 'POST', body: { text } })
}

/** Центр Алматы — начальный вид карты, пока точки нет. */
export const ALMATY: Point = { lat: 43.2389, lon: 76.8897 }
