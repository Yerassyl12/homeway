import { api } from './client'

export interface Point {
  lat: number
  lon: number
}

export type LocationSource = '2gis_link' | 'coordinates' | 'map_pin'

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

export function parseLocation(text: string) {
  return api<ParsedLocation>('/geo/parse', { method: 'POST', body: { text } })
}

/** Центр Алматы — начальный вид карты, пока точки нет. */
export const ALMATY: Point = { lat: 43.2389, lon: 76.8897 }
