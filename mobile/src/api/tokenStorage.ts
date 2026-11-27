import * as SecureStore from 'expo-secure-store'

const KEY = 'homeway.refresh_token'

/** Refresh-токен в зашифрованном хранилище устройства. */
export const tokenStorage = {
  get: (): Promise<string | null> => SecureStore.getItemAsync(KEY),
  set: (value: string): Promise<void> => SecureStore.setItemAsync(KEY, value),
  clear: (): Promise<void> => SecureStore.deleteItemAsync(KEY),
}
