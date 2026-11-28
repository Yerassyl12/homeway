import * as SecureStore from 'expo-secure-store'
import type { VenueBrief } from './api'

const KEY = 'homeway.venue_id'

/** Какое заведение показать: сохранённое (если оно ещё моё) или первое по алфавиту. */
export function pickVenue(venues: VenueBrief[], saved: string | null): VenueBrief | null {
  return venues.find((v) => v.id === saved) ?? venues[0] ?? null
}

export const venueChoice = {
  get: () => SecureStore.getItemAsync(KEY),
  set: (id: string) => SecureStore.setItemAsync(KEY, id),
}
