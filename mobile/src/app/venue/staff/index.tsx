import { useCallback, useState } from 'react'
import { FlatList, Pressable, RefreshControl, StyleSheet, Text, TextInput, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { useFocusEffect, useRouter } from 'expo-router'
import { ApiError } from '../../../api/client'
import { Button, ErrorText, Hint, Title, colors } from '../../../components/ui'
import {
  listEmployees,
  myVenues,
  type Employee,
  type VenueBrief,
} from '../../../features/employees/api'
import { pickVenue, venueChoice } from '../../../features/employees/venueChoice'
import { prettyPhone } from '../../../lib/phone'
import { t } from '../../../strings'

export default function StaffScreen() {
  const router = useRouter()
  const [venues, setVenues] = useState<VenueBrief[] | null>(null)
  const [venue, setVenue] = useState<VenueBrief | null>(null)
  const [q, setQ] = useState('')
  const [items, setItems] = useState<Employee[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  // Мои заведения (при каждом открытии вкладки: админ компании мог добавить новое).
  useFocusEffect(
    useCallback(() => {
      let cancelled = false
      Promise.all([myVenues(), venueChoice.get()]).then(
        ([list, saved]) => {
          if (cancelled) return
          setVenues(list)
          setVenue((current) => pickVenue(list, current?.id ?? saved))
        },
        (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : t.common.error),
      )
      return () => {
        cancelled = true
      }
    }, []),
  )

  const load = useCallback(
    () =>
      venue
        ? listEmployees(venue.id, q).then(
            (page) => {
              setItems(page.items)
              setError(null)
            },
            (e: unknown) => setError(e instanceof ApiError ? e.message : t.common.error),
          )
        : Promise.resolve(),
    [venue, q],
  )

  // Перезагрузка при возврате на экран (после добавления/правки) и при смене поиска.
  useFocusEffect(
    useCallback(() => {
      const timer = setTimeout(() => void load(), q ? 300 : 0)
      return () => clearTimeout(timer)
    }, [load, q]),
  )

  const choose = (v: VenueBrief) => {
    setVenue(v)
    setItems(null)
    void venueChoice.set(v.id)
  }

  if (venues && venues.length === 0) {
    return (
      <SafeAreaView style={styles.screen}>
        <View style={styles.pad}>
          <Title>{t.employees.title}</Title>
          <Hint>{t.employees.noVenue}</Hint>
        </View>
      </SafeAreaView>
    )
  }

  return (
    <SafeAreaView style={styles.screen} edges={['top', 'left', 'right']}>
      <View style={styles.pad}>
        <Title>{t.employees.title}</Title>
        {venues && venues.length > 1 && (
          <View style={styles.chips} accessibilityRole="tablist">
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
        <TextInput
          style={styles.search}
          value={q}
          onChangeText={setQ}
          placeholder={t.employees.search}
          placeholderTextColor={colors.muted}
          accessibilityLabel={t.employees.search}
          clearButtonMode="while-editing"
        />
        {error && <ErrorText>{error}</ErrorText>}
      </View>

      <FlatList
        data={items ?? []}
        keyExtractor={(e) => e.id}
        contentContainerStyle={styles.list}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => {
              setRefreshing(true)
              void load().finally(() => setRefreshing(false))
            }}
          />
        }
        ListEmptyComponent={
          items ? <Hint>{q ? t.employees.nothingFound : t.employees.empty}</Hint> : undefined
        }
        renderItem={({ item }) => (
          <Pressable
            accessibilityRole="button"
            onPress={() => router.push(`/venue/staff/${item.id}`)}
            style={({ pressed }) => [styles.row, pressed && styles.rowPressed]}
          >
            <Text style={styles.name}>{item.full_name}</Text>
            <Text style={styles.meta}>
              {[item.position, prettyPhone(item.phone)].filter(Boolean).join(' · ')}
            </Text>
            {item.home_note && <Text style={styles.meta}>{item.home_note}</Text>}
          </Pressable>
        )}
      />

      {venue && (
        <View style={styles.footer}>
          <Button
            title={t.employees.add}
            onPress={() =>
              router.push({ pathname: '/venue/staff/new', params: { venueId: venue.id } })
            }
          />
        </View>
      )}
    </SafeAreaView>
  )
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  pad: { paddingHorizontal: 20, paddingTop: 20, gap: 12 },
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
  list: { padding: 20, gap: 8 },
  row: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    gap: 2,
  },
  rowPressed: { opacity: 0.7 },
  name: { fontSize: 17, fontWeight: '600', color: colors.text },
  meta: { fontSize: 14, color: colors.muted },
  footer: {
    padding: 16,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
    backgroundColor: colors.surface,
  },
})
