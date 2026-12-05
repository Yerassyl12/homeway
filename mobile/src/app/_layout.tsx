// Фоновая задача GPS должна быть объявлена при запуске, до любого экрана.
import '../features/gps/task'
import { Stack } from 'expo-router'
import { StatusBar } from 'expo-status-bar'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { SessionProvider } from '../features/auth/session'
import { PushSetup } from '../features/push/PushSetup'
import { OtaBanner } from '../features/update/OtaBanner'
import { UpdateBanner } from '../features/update/UpdateBanner'

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <SessionProvider>
        <StatusBar style="dark" />
        <UpdateBanner />
        <OtaBanner />
        <PushSetup />
        <Stack screenOptions={{ headerShown: false }} />
      </SessionProvider>
    </SafeAreaProvider>
  )
}
