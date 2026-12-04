import { useCallback, useMemo, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { useFocusEffect } from 'expo-router'
import { ApiError } from '../../api/client'
import { ErrorText, Hint, Title, colors } from '../../components/ui'
import { listEmployees, myVenues, type Employee, type VenueBrief } from '../../features/employees/api'
import { pickVenue, venueChoice } from '../../features/employees/venueChoice'
import { AnswerCard } from '../../features/shift/AnswerCard'
import { addItem, cancelItem, getShift, updateItem, type Shift, type ShiftItem } from '../../features/shift/api'
import { shiftTitle, timeLeft } from '../../features/shift/helpers'
import { TimeSheet } from '../../features/shift/TimeSheet'
import { VenueTrips } from '../../features/shift/VenueTrips'
import { t } from '../../strings'

interface Row {
  employee: Pick<Employee, 'id' | 'full_name' | 'position'>
  item: ShiftItem | null
}

export default function ShiftScreen() {
  const [venues, setVenues] = useState<VenueBrief[] | null>(null)
  const [venue, setVenue] = useState<VenueBrief | null>(null)
  const [shift, setShift] = useState<Shift | null>(null)
  const [staff, setStaff] = useState<Employee[]>([])
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<Row | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : t.common.error)

  const load = useCallback(async (v: VenueBrief) => {
    const [s, people] = await Promise.all([getShift(v.id), listEmployees(v.id, '')])
    setShift(s)
    setStaff(people.items)
    setError(null)
  }, [])

  useFocusEffect(
    useCallback(() => {
      let cancelled = false
      Promise.all([myVenues(), venueChoice.get()]).then(([list, saved]) => {
        if (cancelled) return
        setVenues(list)
        const chosen = pickVenue(list, saved)
        setVenue((current) => pickVenue(list, current?.id ?? chosen?.id ?? null))
        const target = pickVenue(list, venue?.id ?? chosen?.id ?? null)
        if (target) void load(target).catch(fail)
      }, fail)
      return () => {
        cancelled = true
      }
      // venue — только начальный выбор; смену заведения обрабатывает choose()
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [load]),
  )

  const choose = (v: VenueBrief) => {
    setVenue(v)
    setShift(null)
    void venueChoice.set(v.id)
    void load(v).catch(fail)
  }

  const rows = useMemo<Row[]>(() => {
    if (!shift) return []
    const byEmployee = new Map(shift.items.map((i) => [i.employee_id, i]))
    const all: Row[] = staff.map((e) => ({ employee: e, item: byEmployee.get(e.id) ?? null }))
    // отмеченные, которых уже нет в активном списке, тоже показываем
    for (const i of shift.items) {
      if (!staff.some((e) => e.id === i.employee_id)) {
        all.push({
          employee: { id: i.employee_id, full_name: i.full_name, position: i.position },
          item: i,
        })
      }
    }
    const needle = q.trim().toLowerCase()
    return all
      .filter((r) => shift.can_add || r.item)
      .filter((r) => !needle || r.employee.full_name.toLowerCase().includes(needle))
      .sort((a, b) => Number(Boolean(b.item)) - Number(Boolean(a.item)) || a.employee.full_name.localeCompare(b.employee.full_name))
  }, [shift, staff, q])

  if (venues && venues.length === 0) {
    return (
      <SafeAreaView style={styles.screen}>
        <View style={styles.pad}>
          <Title>{t.tabs.night}</Title>
          <Hint>{t.employees.noVenue}</Hint>
        </View>
      </SafeAreaView>
    )
  }

  return (
    <SafeAreaView style={styles.screen} edges={['top', 'left', 'right']}>
      <ScrollView
        contentContainerStyle={styles.pad}
        keyboardShouldPersistTaps="handled"
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => {
              if (!venue) return
              setRefreshing(true)
              void load(venue)
                .catch(fail)
                .finally(() => setRefreshing(false))
            }}
          />
        }
      >
        <Title>{shift ? t.shift.title(shiftTitle(shift.shift_date)) : t.tabs.night}</Title>
        {venues && venues.length > 1 && (
          <View style={styles.chips}>
            {venues.map((v) => (
              <Pressable
                key={v.id}
                accessibilityRole="tab"
                accessibilityState={{ selected: v.id === venue?.id }}
                onPress={() => choose(v)}
                style={[styles.chip, v.id === venue?.id && styles.chipActive]}
              >
                <Text style={[styles.chipText, v.id === venue?.id && styles.chipTextActive]}>
                  {v.name}
                </Text>
              </Pressable>
            ))}
          </View>
        )}
        {venues?.length === 1 && venue && <Hint>{venue.name}</Hint>}
        {error && <ErrorText>{error}</ErrorText>}

        {venue && <VenueTrips venueId={venue.id} />}

        {shift && <AnswerCard key={`${shift.venue_id}-${shift.answered_at}`} shift={shift} onChange={setShift} />}

        {shift?.needed && (
          <>
            <Text style={styles.section}>{t.shift.listTitle}</Text>
            <Hint>{t.shift.listDeadline(shift.can_add ? timeLeft(shift.list_deadline) : null)}</Hint>
            <Text style={styles.count}>{t.shift.selected(shift.items.length)}</Text>
            {shift.can_add && (
              <TextInput
                style={styles.search}
                value={q}
                onChangeText={setQ}
                placeholder={t.shift.search}
                placeholderTextColor={colors.muted}
                accessibilityLabel={t.shift.search}
              />
            )}
            {staff.length === 0 && <Hint>{t.shift.noStaff}</Hint>}
            {rows.map((r) => (
              <Pressable
                key={r.employee.id}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: Boolean(r.item) }}
                onPress={() => (r.item ? shift.can_change : shift.can_add) && setOpen(r)}
                style={({ pressed }) => [styles.row, r.item && styles.rowOn, pressed && styles.pressed]}
              >
                <View style={[styles.box, r.item && styles.boxOn]}>
                  {r.item && <Text style={styles.tick}>✓</Text>}
                </View>
                <View style={styles.rowText}>
                  <Text style={styles.name}>{r.employee.full_name}</Text>
                  {(r.employee.position || r.item?.override) && (
                    <Text style={styles.meta}>
                      {[r.employee.position, r.item?.override ? t.shift.otherAddress : null]
                        .filter(Boolean)
                        .join(' · ')}
                    </Text>
                  )}
                </View>
                {r.item && <Text style={styles.time}>{r.item.exit_time}</Text>}
              </Pressable>
            ))}
          </>
        )}
      </ScrollView>

      {open && shift && venue && (
        <TimeSheet
          name={open.employee.full_name}
          item={open.item}
          quickTimes={shift.quick_times}
          canRemove={shift.can_change}
          onClose={() => setOpen(null)}
          onSave={async (change) => {
            const next = open.item
              ? await updateItem(open.item.id, change)
              : await addItem(venue.id, open.employee.id, change)
            setShift(next)
            setOpen(null)
          }}
          onRemove={async () => {
            if (!open.item) return
            setShift(await cancelItem(open.item.id))
            setOpen(null)
          }}
        />
      )}
    </SafeAreaView>
  )
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  pad: { padding: 20, gap: 12 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  chipActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { fontSize: 15, color: colors.text },
  chipTextActive: { color: '#fff', fontWeight: '600' },
  section: { fontSize: 18, fontWeight: '700', color: colors.text, marginTop: 8 },
  count: { fontSize: 15, fontWeight: '600', color: colors.primary },
  search: {
    fontSize: 17,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    backgroundColor: colors.surface,
    color: colors.text,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
  },
  rowOn: { borderColor: colors.primary },
  pressed: { opacity: 0.7 },
  box: {
    width: 26,
    height: 26,
    borderRadius: 7,
    borderWidth: 2,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  boxOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  tick: { color: '#fff', fontWeight: '800', fontSize: 16 },
  rowText: { flex: 1, gap: 2 },
  name: { fontSize: 17, fontWeight: '600', color: colors.text },
  meta: { fontSize: 14, color: colors.muted },
  time: { fontSize: 20, fontWeight: '700', color: colors.text, fontVariant: ['tabular-nums'] },
})
