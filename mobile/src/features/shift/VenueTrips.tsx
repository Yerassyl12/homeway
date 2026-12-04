import { useCallback, useState } from 'react'
import { Share, StyleSheet, Text, View } from 'react-native'
import { useFocusEffect } from 'expo-router'
import { api } from '../../api/client'
import { Button, Hint, colors } from '../../components/ui'
import { t } from '../../strings'
import { hhmm } from '../trips/logic'
import { CarsMap } from './CarsMap'

export interface VenueTrip {
  trip_id: string
  label: string
  meeting_at: string
  step: string | null
  driver_name: string | null
  car: string | null
  people: string[]
  url: string
  car_lat: number | null
  car_lon: number | null
}

const s = t.venueTrips

export const venueTrips = (venueId: string) =>
  api<VenueTrip[]>(`/venues/${venueId}/shifts/today/trips`)

/** Сообщение для WhatsApp: кто едет, когда сбор, и ссылка, где видно машину. */
export function shareText(trip: VenueTrip): string {
  return [
    s.message(hhmm(trip.meeting_at)),
    trip.people.join(', '),
    trip.car ? `${trip.driver_name}, ${trip.car}` : '',
    trip.url,
  ]
    .filter(Boolean)
    .join('\n')
}

/** Рейсы заведения после публикации плана: каждому — «Поделиться» ссылкой. */
export function VenueTrips({ venueId }: { venueId: string }) {
  const [trips, setTrips] = useState<VenueTrip[] | null>(null)
  useFocusEffect(
    useCallback(() => {
      let cancelled = false
      const load = () =>
        venueTrips(venueId).then(
          (list) => !cancelled && setTrips(list),
          () => undefined, // нет связи — покажем, что было
        )
      void load()
      const timer = setInterval(() => void load(), 30_000)
      return () => {
        cancelled = true
        clearInterval(timer)
      }
    }, [venueId]),
  )
  if (!trips || trips.length === 0) return null
  return (
    <View style={styles.box}>
      <Text style={styles.section}>{s.title}</Text>
      <Hint>{s.hint}</Hint>
      <CarsMap
        cars={trips.flatMap((x) =>
          x.car_lat !== null && x.car_lon !== null
            ? [{ id: x.trip_id, lat: x.car_lat, lon: x.car_lon, title: `${hhmm(x.meeting_at)} ${x.driver_name ?? ''}` }]
            : [],
        )}
      />
      {trips.map((trip) => (
        <View key={trip.trip_id} style={styles.card}>
          <Text style={styles.time}>{s.meeting(hhmm(trip.meeting_at))}</Text>
          <Text style={styles.line}>{trip.people.join(', ')}</Text>
          <Text style={styles.muted}>
            {trip.driver_name ? `${trip.driver_name}${trip.car ? `, ${trip.car}` : ''}` : s.noDriver}
            {trip.step ? ` · ${s.step[trip.step] ?? ''}` : ''}
          </Text>
          <Button
            title={s.share}
            variant="secondary"
            onPress={() => void Share.share({ message: shareText(trip) })}
          />
        </View>
      ))}
    </View>
  )
}

const styles = StyleSheet.create({
  box: { gap: 10 },
  section: { fontSize: 18, fontWeight: '700', color: colors.text },
  card: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    gap: 6,
  },
  time: { fontSize: 18, fontWeight: '700', color: colors.text },
  line: { fontSize: 16, color: colors.text },
  muted: { fontSize: 14, color: colors.muted },
})
