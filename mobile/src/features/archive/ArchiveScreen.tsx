import { useCallback, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { useFocusEffect } from 'expo-router'
import { ApiError } from '../../api/client'
import { Button, ErrorText, Hint, Title, colors } from '../../components/ui'
import { t } from '../../strings'
import { shiftTitle } from '../shift/helpers'
import { hhmm } from '../trips/logic'
import { byNight, period, type ArchiveTrip } from './api'
import { page, periodOf, shift, title, totals, type Mode, type Period, type Totals } from './periods'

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

const MODES: Mode[] = ['day', 'week', 'month', 'all']
// Первая смена в системе не раньше этого года — дальше «Показать ещё» не листает.
const START = '2026-01-01'

function TotalsCard({ x }: { x: Totals }) {
  const cells: [string, string | number][] = [
    [a.totals.trips, x.trips],
    [a.totals.done, x.done],
    [a.totals.cancelled, x.cancelled],
    [a.totals.people, x.people],
    [a.totals.km, x.km],
  ]
  return (
    <View style={styles.totals} accessibilityLabel={a.totals.title}>
      {cells.map(([name, value]) => (
        <View key={name} style={styles.total}>
          <Text style={styles.totalValue}>{value}</Text>
          <Text style={styles.totalName}>{name}</Text>
        </View>
      ))}
    </View>
  )
}

/**
 * Архив: водителю — его рейсы, админу заведения — рейсы его заведения.
 * День / неделя / месяц — с итогами (водитель получает оплату по месяцам); «Все» — по 30 смен.
 */
export function ArchiveScreen({
  load,
  forVenue,
  header,
}: {
  load: (p: { from: string; to: string }) => Promise<ArchiveTrip[]>
  forVenue: boolean
  header?: React.ReactNode
}) {
  const today = period(new Date()).to
  const [mode, setMode] = useState<Mode>('month')
  const [range, setRange] = useState<Period>(() => periodOf('month', today))
  const [pages, setPages] = useState(1)
  const [trips, setTrips] = useState<ArchiveTrip[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [busy, setBusy] = useState(false)

  const fetchAll = useCallback(async () => {
    setBusy(true)
    try {
      const parts =
        mode === 'all'
          ? await Promise.all(Array.from({ length: pages }, (_, n) => load(page(today, n))))
          : [await load(range)]
      setTrips(parts.flat())
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }, [load, mode, range, pages, today])
  useFocusEffect(
    useCallback(() => {
      void fetchAll()
    }, [fetchAll]),
  )

  const choose = (m: Mode) => {
    setMode(m)
    setPages(1)
    if (m !== 'all') setRange(periodOf(m, today))
  }
  const fixed = mode === 'all' ? null : mode
  const canNext = fixed !== null && range.to < today
  const more = mode === 'all' && page(today, pages).to >= START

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
        <View style={styles.modes} accessibilityRole="tablist">
          {MODES.map((m) => (
            <Pressable
              key={m}
              accessibilityRole="tab"
              accessibilityState={{ selected: m === mode }}
              onPress={() => choose(m)}
              style={[styles.mode, m === mode && styles.modeOn]}
            >
              <Text style={[styles.modeText, m === mode && styles.modeTextOn]}>{a.modes[m]}</Text>
            </Pressable>
          ))}
        </View>
        {fixed && (
          <View style={styles.nav}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={a.prev}
              hitSlop={12}
              onPress={() => setRange(shift(fixed, range, -1))}
            >
              <Text style={styles.arrow}>‹</Text>
            </Pressable>
            <Text style={styles.period}>{title(fixed, range)}</Text>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={a.next}
              accessibilityState={{ disabled: !canNext }}
              disabled={!canNext}
              hitSlop={12}
              onPress={() => setRange(shift(fixed, range, 1))}
            >
              <Text style={[styles.arrow, !canNext && styles.off]}>›</Text>
            </Pressable>
          </View>
        )}
        {trips && fixed && <TotalsCard x={totals(trips)} />}
        {error && <ErrorText>{error}</ErrorText>}
        {trips && trips.length === 0 && !busy && (
          <Hint>{fixed ? a.emptyPeriod : a.empty}</Hint>
        )}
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
        {more && (
          <Button title={a.more} variant="secondary" busy={busy} onPress={() => setPages(pages + 1)} />
        )}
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
  modes: { flexDirection: 'row', gap: 6 },
  mode: {
    flex: 1,
    minHeight: 40,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  modeOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  modeText: { fontSize: 15, color: colors.text },
  modeTextOn: { color: '#fff', fontWeight: '600' },
  nav: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  arrow: { fontSize: 34, lineHeight: 38, color: colors.primary, paddingHorizontal: 12 },
  off: { color: colors.border },
  period: { fontSize: 18, fontWeight: '700', color: colors.text },
  totals: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    paddingVertical: 10,
  },
  total: { width: '33.3%', alignItems: 'center', paddingVertical: 6 },
  totalValue: { fontSize: 22, fontWeight: '700', color: colors.text },
  totalName: { fontSize: 13, color: colors.muted, textAlign: 'center' },
})
