import { useRouter } from 'expo-router'
import { Alert, StyleSheet, Text, View } from 'react-native'
import { useSession } from '../features/auth/session'
import { prettyPhone } from '../lib/phone'
import { t } from '../strings'
import { outboxOf } from '../features/trips/device'
import { DriverInfo } from '../features/driver/DriverInfo'
import { Button, ScrollScreen, Title, colors } from './ui'

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.label}>{label}</Text>
      <Text style={styles.value}>{value}</Text>
    </View>
  )
}

export function ProfileScreen() {
  const { user, logout } = useSession()
  const router = useRouter()
  if (!user) return null

  function leave() {
    const unsent = user?.role === 'driver' ? outboxOf(user.id).queue.length : 0
    if (unsent === 0) return void logout()
    Alert.alert(t.profile.logout, t.trips.logoutUnsent(unsent), [
      { text: t.common.cancel, style: 'cancel' },
      { text: t.profile.logout, style: 'destructive', onPress: () => void logout() },
    ])
  }

  return (
    <ScrollScreen top>
      <Title>{t.tabs.profile}</Title>
      <View style={styles.card}>
        <Row label={t.profile.name} value={user.full_name} />
        <Row label={t.profile.phone} value={prettyPhone(user.phone)} />
        <Row label={t.profile.role} value={t.roles[user.role]} />
      </View>
      {user.role === 'driver' && <DriverInfo />}
      <Button
        title={t.profile.changePassword}
        variant="secondary"
        onPress={() => router.push('/change-password')}
      />
      <Button title={t.profile.logout} variant="danger" onPress={leave} />
    </ScrollScreen>
  )
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    paddingHorizontal: 16,
  },
  row: {
    paddingVertical: 14,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: 2,
  },
  label: { fontSize: 13, color: colors.muted },
  value: { fontSize: 17, color: colors.text },
})
