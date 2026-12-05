import { File } from 'expo-file-system'
import * as ImagePicker from 'expo-image-picker'
import { api, apiImage, apiUpload } from '../../api/client'
import type { LocationValue, Point } from '../../api/geo'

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

/** Водитель сам меняет адрес дома. */
export function saveMyHome(home: LocationValue, home_note: string | null) {
  return api<DriverProfile>('/me/home', { method: 'PUT', body: { home, home_note } })
}

/** Снять машину камерой или выбрать фото из галереи. null — передумал; 'denied' — нет доступа. */
export async function pickCarPhoto(from: 'camera' | 'gallery'): Promise<string | 'denied' | null> {
  if (from === 'camera') {
    const permission = await ImagePicker.requestCameraPermissionsAsync()
    if (!permission.granted) return 'denied'
  }
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], quality: 0.7 }
  const result =
    from === 'camera'
      ? await ImagePicker.launchCameraAsync(options)
      : await ImagePicker.launchImageLibraryAsync(options)
  return result.canceled ? null : result.assets[0].uri
}

export function uploadCarPhoto(uri: string) {
  return apiUpload('/me/vehicle/photo', 'photo', new File(uri))
}
