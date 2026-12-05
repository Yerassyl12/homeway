import { useCallback, useEffect, useState } from 'react'
import { Image, StyleSheet, Text, View } from 'react-native'
import { ApiError } from '../../api/client'
import type { LocationValue } from '../../api/geo'
import { LocationField } from '../../components/LocationField'
import { MapPicker } from '../../components/MapPicker'
import { Button, ErrorText, Field, Hint, colors } from '../../components/ui'
import { t } from '../../strings'
import {
  myDriverProfile,
  pickCarPhoto,
  saveMyHome,
  uploadCarPhoto,
  vehiclePhoto,
  type DriverProfile,
} from './api'

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.label}>{label}</Text>
      <Text style={styles.value}>{value}</Text>
    </View>
  )
}

/**
 * «Моя машина» и «Мой дом» в профиле водителя.
 * Фото машины и адрес дома водитель меняет сам; марку, цвет и номер — админ компании.
 */
export function DriverInfo() {
  const [profile, setProfile] = useState<DriverProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [photo, setPhoto] = useState<string | null>(null)

  const [busy, setBusy] = useState<'camera' | 'gallery' | 'home' | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [home, setHome] = useState<LocationValue | null>(null)
  const [note, setNote] = useState('')

  const apply = useCallback((p: DriverProfile) => {
    setProfile(p)
    if (p.vehicle?.has_photo) {
      vehiclePhoto(p.vehicle).then(setPhoto, () => undefined) // без фото карточка всё равно полезна
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    myDriverProfile().then(
      (p) => !cancelled && apply(p),
      (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : t.common.error),
    )
    return () => {
      cancelled = true
    }
  }, [apply])

  async function changePhoto(from: 'camera' | 'gallery') {
    setMessage(null)
    const uri = await pickCarPhoto(from)
    if (uri === 'denied') return setMessage(t.driver.cameraDenied)
    if (!uri) return
    setBusy(from)
    try {
      await uploadCarPhoto(uri)
      setPhoto(uri)
      setMessage(t.driver.photoSaved)
      myDriverProfile().then(apply, () => undefined)
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(null)
    }
  }

  function startEdit() {
    setHome(profile?.home ? { point: profile.home, source: 'map_pin' } : null)
    setNote(profile?.home_note ?? '')
    setMessage(null)
    setEditing(true)
  }

  async function saveHome() {
    if (!home) return
    setBusy('home')
    try {
      setProfile(await saveMyHome(home, note.trim() || null))
      setEditing(false)
      setMessage(t.driver.homeSaved)
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(null)
    }
  }

  if (error) return <ErrorText>{error}</ErrorText>
  if (!profile) return null
  const { vehicle, home: savedHome } = profile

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
      {vehicle && (
        <View style={styles.buttons}>
          <Button
            title={t.driver.takeCarPhoto}
            variant="secondary"
            busy={busy === 'camera'}
            disabled={busy !== null}
            onPress={() => void changePhoto('camera')}
          />
          <Button
            title={t.driver.pickCarPhoto}
            variant="secondary"
            busy={busy === 'gallery'}
            disabled={busy !== null}
            onPress={() => void changePhoto('gallery')}
          />
        </View>
      )}
      {message && <Hint>{message}</Hint>}

      <Text style={styles.section}>{t.driver.home}</Text>
      {editing ? (
        <>
          <LocationField value={home} onChange={setHome} label={t.driver.homeAddress} />
          <Field label={t.driver.homeNote} value={note} onChangeText={setNote} maxLength={500} />
          <Button
            title={t.driver.saveHome}
            busy={busy === 'home'}
            disabled={!home || busy !== null}
            onPress={() => void saveHome()}
          />
          <Button title={t.common.cancel} variant="secondary" onPress={() => setEditing(false)} />
        </>
      ) : (
        <>
          {savedHome ? (
            <>
              <MapPicker point={savedHome} height={180} />
              {profile.home_note && <Hint>{profile.home_note}</Hint>}
            </>
          ) : (
            <Hint>{t.driver.noHome}</Hint>
          )}
          <Button title={t.driver.changeHome} variant="secondary" onPress={startEdit} />
        </>
      )}
    </>
  )
}

const styles = StyleSheet.create({
  buttons: { gap: 8 },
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
