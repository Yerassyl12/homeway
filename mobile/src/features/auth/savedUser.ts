import * as SecureStore from 'expo-secure-store'
import type { UserOut } from '../../api/client'

const KEY = 'homeway.user'

/** Кто вошёл: чтобы водитель открыл свои рейсы и без связи. */
export const savedUser = {
  get: async (): Promise<UserOut | null> => {
    const raw = await SecureStore.getItemAsync(KEY)
    return raw ? (JSON.parse(raw) as UserOut) : null
  },
  set: (user: UserOut) => SecureStore.setItemAsync(KEY, JSON.stringify(user)),
  clear: () => SecureStore.deleteItemAsync(KEY),
}
