import { useState } from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { ApiError } from '../api/client'
import {
  isLinkOrCoords,
  parseLocation,
  searchAddress,
  type AddressHit,
  type LocationValue,
} from '../api/geo'
import { t } from '../strings'
import { MapPicker } from './MapPicker'
import { Button, ErrorText, Field, Hint } from './ui'

/**
 * Три способа: написать адрес («Панфилова 26») → выбрать вариант; вставить ссылку 2GIS
 * или координаты; нажать на карту. Найденная точка — на карте. Точку можно поправить пальцем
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
  const [hits, setHits] = useState<AddressHit[]>([])
  const [streetOnly, setStreetOnly] = useState(false)

  async function find() {
    if (!text.trim()) return
    setBusy(true)
    setError(null)
    setHits([])
    try {
      if (!isLinkOrCoords(text)) {
        const found = await searchAddress(text)
        if (found.length === 0) setError(t.location.notFound)
        else if (found.length === 1) choose(found[0])
        else setHits(found)
        return
      }
      const found = await parseLocation(text)
      setStreetOnly(false)
      setApproximate(found.approximate)
      onChange({ point: { lat: found.lat, lon: found.lon }, source: found.source, link: found.link })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  function choose(hit: AddressHit) {
    setHits([])
    setApproximate(false)
    setStreetOnly(!hit.exact)
    onChange({ point: { lat: hit.lat, lon: hit.lon }, source: 'address', link: null })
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
      {hits.map((hit) => (
        <Pressable
          key={`${hit.label}-${hit.lat}`}
          accessibilityRole="button"
          onPress={() => choose(hit)}
          style={styles.hit}
        >
          <Text style={styles.hitText}>{hit.label}</Text>
          {!hit.exact && <Text style={styles.hitNote}>{t.location.streetOnlyShort}</Text>}
        </Pressable>
      ))}
      {streetOnly && value?.source === 'address' && (
        <Text style={styles.warn}>{t.location.streetOnly}</Text>
      )}
      {approximate && value?.source === '2gis_link' && (
        <Text style={styles.warn}>{t.location.approximate}</Text>
      )}
      <MapPicker
        point={value?.point ?? null}
        onChange={(point) => {
          setApproximate(false)
          setStreetOnly(false)
          onChange({ point, source: 'map_pin', link: null })
        }}
      />
      <Hint>{value ? t.location.sourceHint[value.source] : t.location.emptyHint}</Hint>
    </View>
  )
}

const styles = StyleSheet.create({
  box: { gap: 10 },
  hit: {
    borderWidth: 1,
    borderColor: '#d0d7de',
    borderRadius: 8,
    paddingVertical: 12,
    paddingHorizontal: 14,
  },
  hitText: { fontSize: 16, color: '#1f2328' },
  hitNote: { fontSize: 13, color: '#59636e', marginTop: 2 },
  warn: {
    color: '#9a6700',
    backgroundColor: '#fff8c5',
    borderRadius: 8,
    padding: 10,
    fontSize: 14,
    overflow: 'hidden',
  },
})

