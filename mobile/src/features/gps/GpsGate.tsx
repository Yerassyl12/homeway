import { useState } from 'react'
import { Linking, Modal, StyleSheet, Text, View } from 'react-native'
import * as Device from 'expo-device'
import * as IntentLauncher from 'expo-intent-launcher'
import { Button, Hint, ScrollScreen, Title, colors } from '../../components/ui'
import { t } from '../../strings'
import { batteryTips } from './logic'
import { ask, isAndroid, type Access } from './tracker'

const g = t.gps

/** Без GPS «всегда» смену не начать: объясняем по шагам и ведём в настройки. */
export function GpsGate({
  state,
  onRetry,
  onClose,
}: {
  state: Exclude<Access, 'ok'>
  onRetry: (next: Access) => void
  onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  const tips = batteryTips(Device.brand ?? Device.manufacturer)

  async function grant() {
    setBusy(true)
    try {
      if (state === 'gps-off' && isAndroid) {
        await IntentLauncher.startActivityAsync(IntentLauncher.ActivityAction.LOCATION_SOURCE_SETTINGS)
      } else if (state === 'need-location') {
        onRetry(await ask())
        return
      } else {
        // «Разрешить всегда» Android и iPhone дают выбрать только в настройках.
        const next = await ask()
        if (next !== 'ok') await Linking.openSettings()
        onRetry(next)
        return
      }
      onRetry(state)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal visible animationType="slide" onRequestClose={onClose}>
      <ScrollScreen top>
        <Title>{g.title}</Title>
        <Hint>{g.why}</Hint>
        <View style={styles.box}>
          <Text style={styles.step}>{g.steps[state]}</Text>
        </View>
        {state !== 'unsupported' && <Button title={g.grant[state]} busy={busy} onPress={() => void grant()} />}
        {isAndroid && state !== 'unsupported' && (
          <>
            <Text style={styles.section}>{g.batteryTitle}</Text>
            {tips.map((tip) => (
              <Text key={tip} style={styles.tip}>
                • {tip}
              </Text>
            ))}
            <Button
              title={g.batterySettings}
              variant="secondary"
              onPress={() =>
                void IntentLauncher.startActivityAsync(
                  IntentLauncher.ActivityAction.IGNORE_BATTERY_OPTIMIZATION_SETTINGS,
                ).catch(() => Linking.openSettings())
              }
            />
          </>
        )}
        <Button title={t.common.cancel} variant="secondary" onPress={onClose} />
      </ScrollScreen>
    </Modal>
  )
}

const styles = StyleSheet.create({
  box: { backgroundColor: '#fff4ce', borderRadius: 10, padding: 14 },
  step: { fontSize: 16, color: '#7a4d00', lineHeight: 22 },
  section: { fontSize: 18, fontWeight: '700', color: colors.text, marginTop: 8 },
  tip: { fontSize: 15, color: colors.text, lineHeight: 21 },
})
