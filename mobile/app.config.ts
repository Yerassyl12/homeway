import type { ConfigContext, ExpoConfig } from 'expo/config'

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
  return {
    ...config,
    name: config.name ?? 'HomeWay',
    slug: config.slug ?? 'homeway',
    android: { ...config.android, versionCode },
    ios: { ...config.ios, buildNumber: String(versionCode) },
    plugins,
  }
}
