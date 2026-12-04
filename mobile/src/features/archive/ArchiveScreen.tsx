import { useCallback, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { useFocusEffect } from 'expo-router'
import { ApiError } from '../../api/client'
import { ErrorText, Hint, Title, colors } from '../../components/ui'
import { t } from '../../strings'
import { shiftTitle } from '../shift/helpers'
import { hhmm } from '../trips/logic'
import { byNight, period, type ArchiveTrip } from './api'

const a = t.archive

function Trip({ trip, forVenue }: { trip: ArchiveTrip; forVenue: boolean }) {
  const [open, setOpen] = useState(false)
  const came = trip.people.filter((p) => p.came).length
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ expanded: open }}
      onPress={() => setOpen(!open)}
      style={styles.card}
    >
      <View style={styles.row}>
        <Text style={styles.title}>
          {hhmm(trip.meeting_at)} {forVenue ? (trip.driver_name ?? a.noDriver) : trip.venue_name}
        </Text>
        <Text style={[styles.badge, trip.step === 'cancelled' && styles.bad]}>
          {a.step[trip.step ?? 'none']}
        </Text>
      </View>
      <Text style={styles.muted}>
        {a.people(came, trip.people.length)}
        {trip.distance_m ? ` · ${(trip.distance_m / 1000).toFixed(1)} ${a.km}` : ''}
        {trip.by_admin ? ` · ${a.byAdmin}` : ''}
      </Text>
      {open && (
        <View style={styles.more}>
          {forVenue && trip.car && <Text style={styles.line}>{trip.car}</Text>}
          {!forVenue && <Text style={styles.line}>{trip.label}</Text>}
          <Text style={styles.muted}>
            {a.times(
              trip.arrived_at ? hhmm(trip.arrived_at) : '—',
              trip.departed_at ? hhmm(trip.departed_at) : '—',
              trip.finished_at ? hhmm(trip.finished_at) : '—',
            )}
          </Text>
          {trip.people.map((p) => (
            <Text key={p.item_id} style={styles.line}>
              {p.came === true ? '✓' : p.came === false ? '✗' : '·'} {p.full_name}
              {p.came === false ? ` — ${a.didNotCome}` : ''}
            </Text>
          ))}
        </View>
      )}
    </Pressable>
  )
}

/** Архив за 30 смен: водителю — его рейсы, админу заведения — рейсы его заведения. */
export function ArchiveScreen({
  load,
  forVenue,
  header,
}: {
  load: (p: { from: string; to: string }) => Promise<ArchiveTrip[]>
  forVenue: boolean
  header?: React.ReactNode
}) {
  const [trips, setTrips] = useState<ArchiveTrip[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  const fetchAll = useCallback(
    () =>
      load(period(new Date())).then(
        (list) => {
          setTrips(list)
          setError(null)
        },
        (e: unknown) => setError(e instanceof ApiError ? e.message : t.common.error),
      ),
    [load],
  )
  useFocusEffect(
    useCallback(() => {
      void fetchAll()
    }, [fetchAll]),
  )

  return (
    <SafeAreaView style={styles.screen} edges={['top', 'left', 'right']}>
      <ScrollView
        contentContainerStyle={styles.pad}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => {
              setRefreshing(true)
              void fetchAll().finally(() => setRefreshing(false))
            }}
          />
        }
      >
        <Title>{t.tabs.archive}</Title>
        {header}
        {error && <ErrorText>{error}</ErrorText>}
        {trips && trips.length === 0 && <Hint>{a.empty}</Hint>}
        {trips &&
          byNight(trips).map((n) => (
            <View key={n.date} style={styles.night}>
              <Text style={styles.date}>
                {shiftTitle(n.date)} · {a.trips(n.trips.length)}
              </Text>
              {n.trips.map((trip) => (
                <Trip key={trip.run_id} trip={trip} forVenue={forVenue} />
              ))}
            </View>
          ))}
      </ScrollView>
    </SafeAreaView>
  )
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  pad: { padding: 20, gap: 14 },
  night: { gap: 8 },
  date: { fontSize: 18, fontWeight: '700', color: colors.text },
  card: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    gap: 4,
  },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
  title: { fontSize: 17, fontWeight: '600', color: colors.text, flex: 1 },
  badge: { fontSize: 14, color: colors.muted },
  bad: { color: colors.danger },
  muted: { fontSize: 14, color: colors.muted },
  line: { fontSize: 15, color: colors.text },
  more: { gap: 4, marginTop: 6 },
})
