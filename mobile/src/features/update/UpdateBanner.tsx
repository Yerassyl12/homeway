import { useEffect, useState } from 'react'
import { Linking, Platform, Pressable, StyleSheet, Text } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import * as Application from 'expo-application'
import { api } from '../../api/client'
import { t } from '../../strings'

interface Latest {
  android_version_code: number
  android_apk_url: string
}

/** Есть версия новее установленной. В Expo Go номера сборки нет — там не предлагаем. */
export function needsUpdate(installed: string | null, latest: Latest): boolean {
  const mine = Number(installed ?? 0)
  return Boolean(latest.android_apk_url) && mine > 0 && latest.android_version_code > mine
}

/** Вышла новая версия — предлагаем скачать APK. Только Android; на iPhone обновляет магазин. */
export function UpdateBanner() {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (Platform.OS !== 'android') return
    let cancelled = false
    api<Latest>('/app/version').then(
      (latest) => {
        if (!cancelled && needsUpdate(Application.nativeBuildVersion, latest)) {
          setUrl(latest.android_apk_url)
        }
      },
      () => undefined, // нет связи — проверим при следующем запуске
    )
    return () => {
      cancelled = true
    }
  }, [])
  if (!url) return null
  return (
    <SafeAreaView edges={['top']} style={styles.banner}>
      <Pressable accessibilityRole="link" onPress={() => void Linking.openURL(url)}>
        <Text style={styles.text}>{t.update.available}</Text>
      </Pressable>
    </SafeAreaView>
  )
}

const styles = StyleSheet.create({
  banner: { backgroundColor: '#1f6feb', paddingHorizontal: 16, paddingBottom: 10 },
  text: { color: '#fff', fontSize: 15, fontWeight: '600', textAlign: 'center' },
})
