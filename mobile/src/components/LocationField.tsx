import { useState } from 'react'
import { StyleSheet, Text, View } from 'react-native'
import { ApiError } from '../api/client'
import { parseLocation, type LocationValue } from '../api/geo'
import { t } from '../strings'
import { MapPicker } from './MapPicker'
import { Button, ErrorText, Field, Hint } from './ui'

/**
 * «Ссылка 2GIS или координаты» → точка на карте. Точку можно поправить пальцем
 * (перетащить маркер или нажать на карту) — тогда источник становится map_pin.
 */
export function LocationField({
  value,
  onChange,
  label,
}: {
  value: LocationValue | null
  onChange: (value: LocationValue) => void
  label: string
}) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [approximate, setApproximate] = useState(false)
  const [busy, setBusy] = useState(false)

  async function find() {
    if (!text.trim()) return
    setBusy(true)
    setError(null)
    try {
      const found = await parseLocation(text)
      setApproximate(found.approximate)
      onChange({ point: { lat: found.lat, lon: found.lon }, source: found.source, link: found.link })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <View style={styles.box}>
      <Field
        label={label}
        value={text}
        onChangeText={setText}
        placeholder={t.location.placeholder}
        autoCapitalize="none"
        autoCorrect={false}
        onSubmitEditing={() => void find()}
        returnKeyType="search"
      />
      <Button
        title={t.location.find}
        variant="secondary"
        busy={busy}
        disabled={!text.trim()}
        onPress={() => void find()}
      />
      {error && <ErrorText>{error}</ErrorText>}
      {approximate && value?.source === '2gis_link' && (
        <Text style={styles.warn}>{t.location.approximate}</Text>
      )}
      <MapPicker
        point={value?.point ?? null}
        onChange={(point) => {
          setApproximate(false)
          onChange({ point, source: 'map_pin', link: null })
        }}
      />
      <Hint>{value ? t.location.sourceHint[value.source] : t.location.emptyHint}</Hint>
    </View>
  )
}

const styles = StyleSheet.create({
  box: { gap: 10 },
  warn: {
    color: '#9a6700',
    backgroundColor: '#fff8c5',
    borderRadius: 8,
    padding: 10,
    fontSize: 14,
    overflow: 'hidden',
  },
})

