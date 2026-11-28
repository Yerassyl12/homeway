import { api, apiImage } from '../../api/client'
import type { Point } from '../../api/geo'

export interface Vehicle {
  id: string
  plate: string
  plate_display: string
  make_model: string
  color: string
  seats: 4 | 6
  has_photo: boolean
  updated_at: string
}

export interface DriverProfile {
  id: string
  home: Point | null
  home_note: string | null
  preferred_venues: { id: string; name: string }[]
  vehicle: Vehicle | null
}

export function myDriverProfile() {
  return api<DriverProfile>('/me/driver-profile')
}

/** Фото машины (с токеном; в URL токен не кладём). */
export function vehiclePhoto(vehicle: Vehicle) {
  return apiImage(`/vehicles/${vehicle.id}/photo`)
}
