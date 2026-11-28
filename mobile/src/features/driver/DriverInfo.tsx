import { useEffect, useState } from 'react'
import { Image, StyleSheet, Text, View } from 'react-native'
import { ApiError } from '../../api/client'
import { MapPicker } from '../../components/MapPicker'
import { ErrorText, Hint, colors } from '../../components/ui'
import { t } from '../../strings'
import { myDriverProfile, vehiclePhoto, type DriverProfile } from './api'

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.label}>{label}</Text>
      <Text style={styles.value}>{value}</Text>
    </View>
  )
}

/** «Моя машина» и «Мой дом» в профиле водителя. Только просмотр: меняет админ компании. */
export function DriverInfo() {
  const [profile, setProfile] = useState<DriverProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [photo, setPhoto] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    myDriverProfile().then(
      (p) => {
        if (cancelled) return
        setProfile(p)
        if (p.vehicle?.has_photo) {
          vehiclePhoto(p.vehicle).then(
            (uri) => !cancelled && setPhoto(uri),
            () => undefined, // без фото карточка всё равно полезна
          )
        }
      },
      (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : t.common.error),
    )
    return () => {
      cancelled = true
    }
  }, [])

  if (error) return <ErrorText>{error}</ErrorText>
  if (!profile) return null
  const { vehicle, home } = profile

  return (
    <>
      <Text style={styles.section}>{t.driver.vehicle}</Text>
      {vehicle ? (
        <View style={styles.card}>
          {vehicle.has_photo && (
            <Image
              style={styles.photo}
              accessibilityLabel={t.driver.photo}
              source={photo ? { uri: photo } : undefined}
            />
          )}
          <View style={styles.plateRow}>
            <Text style={styles.plate}>{vehicle.plate_display}</Text>
          </View>
          <Row label={t.driver.makeModel} value={vehicle.make_model} />
          <Row label={t.driver.color} value={vehicle.color} />
          <Row label={t.driver.seats} value={t.driver.seatsValue(vehicle.seats)} />
        </View>
      ) : (
        <Hint>{t.driver.noVehicle}</Hint>
      )}

      <Text style={styles.section}>{t.driver.home}</Text>
      {home ? (
        <>
          <MapPicker point={home} height={180} />
          {profile.home_note && <Hint>{profile.home_note}</Hint>}
        </>
      ) : (
        <Hint>{t.driver.noHome}</Hint>
      )}
    </>
  )
}

const styles = StyleSheet.create({
  section: { fontSize: 18, fontWeight: '700', color: colors.text, marginTop: 6 },
  card: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    paddingHorizontal: 16,
    paddingBottom: 4,
    overflow: 'hidden',
  },
  photo: { height: 180, marginHorizontal: -16, backgroundColor: '#eef1f4' },
  plateRow: { paddingTop: 14, alignItems: 'flex-start' },
  plate: {
    fontSize: 20,
    fontWeight: '700',
    letterSpacing: 1,
    color: colors.text,
    borderWidth: 2,
    borderColor: colors.text,
    borderRadius: 6,
    paddingHorizontal: 10,
    paddingVertical: 2,
    fontVariant: ['tabular-nums'],
  },
  row: {
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: 2,
  },
  label: { fontSize: 13, color: colors.muted },
  value: { fontSize: 17, color: colors.text },
})
