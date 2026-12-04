import { useCallback, useEffect, useState } from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { colors } from '../../components/ui'
import { ArchiveScreen } from '../../features/archive/ArchiveScreen'
import { venueArchive } from '../../features/archive/api'
import { myVenues, type VenueBrief } from '../../features/employees/api'
import { pickVenue, venueChoice } from '../../features/employees/venueChoice'

export default function VenueArchiveScreen() {
  const [venues, setVenues] = useState<VenueBrief[]>([])
  const [venue, setVenue] = useState<VenueBrief | null>(null)
  useEffect(() => {
    void Promise.all([myVenues(), venueChoice.get()]).then(([list, saved]) => {
      setVenues(list)
      setVenue(pickVenue(list, saved))
    })
  }, [])
  const load = useCallback(
    (p: { from: string; to: string }) => (venue ? venueArchive(venue.id, p) : Promise.resolve([])),
    [venue],
  )
  return (
    <ArchiveScreen
      key={venue?.id ?? 'none'}
      load={load}
      forVenue
      header={
        venues.length > 1 && (
          <View style={styles.chips}>
            {venues.map((v) => (
              <Pressable
                key={v.id}
                accessibilityRole="tab"
                accessibilityState={{ selected: v.id === venue?.id }}
                onPress={() => {
                  setVenue(v)
                  void venueChoice.set(v.id)
                }}
                style={[styles.chip, v.id === venue?.id && styles.active]}
              >
                <Text style={[styles.text, v.id === venue?.id && styles.activeText]}>{v.name}</Text>
              </Pressable>
            ))}
          </View>
        )
      }
    />
  )
}

const styles = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 20,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  active: { backgroundColor: colors.primary, borderColor: colors.primary },
  text: { fontSize: 15, color: colors.text },
  activeText: { color: '#fff', fontWeight: '600' },
})
