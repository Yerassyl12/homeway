/** Всё, что зависит от телефона: хранилище, камера, 2GIS, звонок. */
import { randomUUID } from 'expo-crypto'
import { Directory, File, Paths } from 'expo-file-system'
import * as ImagePicker from 'expo-image-picker'
import Storage from 'expo-sqlite/kv-store'
import { Linking } from 'react-native'
import type { Point } from '../../api/geo'
import { sendEvents, uploadPhoto } from './api'
import { gisApp, gisWeb } from './logic'
import { Outbox } from './outbox'
import type { Contact, Shift } from './types'

const boxes = new Map<string, Outbox>()

/** Очередь своя у каждого водителя: сменили аккаунт — чужие нажатия не уйдут под новым. */
export function outboxOf(userId: string): Outbox {
  const key = `outbox:${userId}`
  let box = boxes.get(userId)
  if (!box) {
    box = new Outbox({
      load: () => Storage.getItem(key),
      save: (value) => Storage.setItem(key, value),
      send: sendEvents,
      upload: uploadPhoto,
      removeFile: (uri) => {
        try {
          const file = new File(uri)
          if (file.exists) file.delete()
        } catch {
          // Файла уже нет — и хорошо.
        }
      },
      uuid: randomUUID,
      now: Date.now,
    })
    boxes.set(userId, box)
  }
  return box
}

async function read<T>(key: string): Promise<T | null> {
  const raw = await Storage.getItem(key)
  return raw ? (JSON.parse(raw) as T) : null
}

export const saved = {
  shift: (userId: string) => read<Shift>(`shift:${userId}`),
  setShift: (userId: string, shift: Shift) => Storage.setItem(`shift:${userId}`, JSON.stringify(shift)),
  contact: () => read<Contact>('contact'),
  setContact: (contact: Contact) => Storage.setItem('contact', JSON.stringify(contact)),
}

/** Камера кладёт снимок во временную папку — переносим туда, где система его не удалит. */
async function keep(uri: string): Promise<string> {
  const dir = new Directory(Paths.document, 'trip-photos')
  if (!dir.exists) dir.create()
  const target = new File(dir, `${randomUUID()}.jpg`)
  await new File(uri).copy(target)
  return target.uri
}

const CAMERA = 'camera'

/** Снимок; null — водитель закрыл камеру; 'denied' — нет разрешения. */
export async function takePhoto(userId: string, runId: string): Promise<string | 'denied' | null> {
  const permission = await ImagePicker.requestCameraPermissionsAsync()
  if (!permission.granted) return 'denied'
  // Android может закрыть приложение, пока открыта камера: запомним, для какого рейса снимали.
  await Storage.setItem(CAMERA, JSON.stringify({ userId, runId }))
  const result = await ImagePicker.launchCameraAsync({ mediaTypes: ['images'], quality: 0.6 })
  await Storage.removeItem(CAMERA)
  return result.canceled ? null : keep(result.assets[0].uri)
}

/** Снимок, который Android не успел отдать приложению до перезапуска. */
export async function lostPhoto(userId: string): Promise<{ runId: string; uri: string } | null> {
  const note = await read<{ userId: string; runId: string }>(CAMERA)
  if (!note) return null
  await Storage.removeItem(CAMERA)
  const result = await ImagePicker.getPendingResultAsync()
  if (note.userId !== userId || !result || !('assets' in result) || !result.assets?.length) return null
  return { runId: note.runId, uri: await keep(result.assets[0].uri) }
}

export async function open2gis(point: Point): Promise<void> {
  try {
    await Linking.openURL(gisApp(point)) // приложение
  } catch {
    await Linking.openURL(gisWeb(point)).catch(() => undefined) // не установлено — сайт
  }
}

/** Ссылка 2GIS на сайте: Android откроет её в приложении 2GIS, если оно стоит. */
export const openLink = (url: string) => Linking.openURL(url).catch(() => undefined)

export const call = (phone: string) => Linking.openURL(`tel:${phone}`).catch(() => undefined)
export const openSettings = () => Linking.openSettings()
