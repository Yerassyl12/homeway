import { existsSync } from 'node:fs'
import type { ConfigContext, ExpoConfig } from 'expo/config'

// Ключ Firebase для уведомлений — вне git (local/firebase). Нет файла — сборка без уведомлений.
const FIREBASE = '../local/firebase/google-services.json'

/**
 * Настройки поверх app.json, которые зависят от сборки.
 * HOMEWAY_VERSION_CODE — номер сборки (растёт с каждой версией, без этого APK не ставится поверх).
 * HOMEWAY_ALLOW_HTTP=1 — только для проверки дома: сервер на Mac без HTTPS. Рабочая сборка — только HTTPS.
 */
export default ({ config }: ConfigContext): ExpoConfig => {
  const versionCode = Number(process.env.HOMEWAY_VERSION_CODE ?? 1)
  const plugins = [...(config.plugins ?? [])]
  plugins.push([
    'expo-build-properties',
    {
      android: {
        usesCleartextTraffic: process.env.HOMEWAY_ALLOW_HTTP === '1',
        // Сжатие кода (R8) вырезает базу WorkManager, на которой работают фоновые задачи GPS:
        // приложение падало при запуске. Эти классы оставляем целиком.
        extraProguardRules: [
          '-keep class * extends androidx.room.RoomDatabase { <init>(); }',
          '-keep class androidx.work.impl.** { *; }',
          '-keep class org.maplibre.** { *; }',
        ].join('\n'),
      },
    },
  ])
  plugins.push('./plugins/withReleaseSigning')
  plugins.push(['expo-notifications', { color: '#1d4ed8', defaultChannel: 'homeway' }])
  // Обновления по воздуху: приложение берёт новые экраны с нашего сервера (без переустановки APK).
  // Версия «рантайма» = версия приложения. Поменялась нативная часть (разрешения, модули) —
  // поднять version в app.json и собрать новый APK; старые APK такие обновления не получат.
  const api = (process.env.EXPO_PUBLIC_API_URL ?? 'http://10.0.2.2:8000').replace(/\/$/, '')
  return {
    ...config,
    runtimeVersion: { policy: 'appVersion' },
    updates: {
      url: `${api}/api/v1/updates/manifest`,
      enabled: true,
      checkAutomatically: 'ON_LOAD',
      fallbackToCacheTimeout: 0,
    },
    name: config.name ?? 'HomeWay',
    slug: config.slug ?? 'homeway',
    android: {
      ...config.android,
      versionCode,
      ...(existsSync(FIREBASE) ? { googleServicesFile: FIREBASE } : {}),
    },
    ios: { ...config.ios, buildNumber: String(versionCode) },
    plugins,
  }
}
