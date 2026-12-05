import { useEffect, useRef, useState } from 'react'
import { AppState, Pressable, StyleSheet, Text } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import * as Updates from 'expo-updates'
import { t } from '../../strings'

const EVERY_MS = 5 * 60_000

/** Проверять ли снова: не чаще раза в 5 минут. */
export const dueCheck = (last: number, now: number) => last === 0 || now - last >= EVERY_MS

/**
 * Новые экраны «по воздуху». Во время смены приложение не закрывается (держит запись GPS),
 * поэтому проверка при запуске до водителя не доходит. Проверяем и при каждом открытии;
 * скачали — полоска «Обновить». Перезапуск экранов: GPS и неотправленные нажатия сохраняются.
 */
export function OtaBanner() {
  const [ready, setReady] = useState(false)
  const last = useRef(0)

  useEffect(() => {
    if (!Updates.isEnabled) return
    let cancelled = false
    async function check() {
      if (!dueCheck(last.current, Date.now())) return
      last.current = Date.now()
      try {
        const found = await Updates.checkForUpdateAsync()
        if (!found.isAvailable) return
        const got = await Updates.fetchUpdateAsync()
        if (got.isNew && !cancelled) setReady(true)
      } catch {
        // нет связи с сервером — проверим при следующем открытии
      }
    }
    void check()
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') void check()
    })
    return () => {
      cancelled = true
      sub.remove()
    }
  }, [])

  if (!ready) return null
  return (
    <SafeAreaView edges={['top']} style={styles.banner}>
      <Pressable accessibilityRole="button" onPress={() => void Updates.reloadAsync()}>
        <Text style={styles.text}>{t.update.ota}</Text>
      </Pressable>
    </SafeAreaView>
  )
}

const styles = StyleSheet.create({
  banner: { backgroundColor: '#1a7f37', paddingHorizontal: 16, paddingBottom: 10 },
  text: { color: '#fff', fontSize: 15, fontWeight: '600', textAlign: 'center' },
})
