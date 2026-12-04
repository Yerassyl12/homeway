import { StyleSheet, Text, View } from 'react-native'
import { Camera, Map, Marker } from '@maplibre/maplibre-react-native'
import { MAP_STYLE_URL } from '../../components/mapStyle'
import { colors } from '../../components/ui'

export interface Car {
  id: string
  lat: number
  lon: number
  title: string
}

const PAD = 0.005

/** Машины рейсов заведения, пока рейс идёт. Карта сама охватывает все машины. */
export function CarsMap({ cars }: { cars: Car[] }) {
  if (cars.length === 0) return null
  const lats = cars.map((c) => c.lat)
  const lons = cars.map((c) => c.lon)
  return (
    <View style={styles.box}>
      <Map style={styles.map} mapStyle={MAP_STYLE_URL} logo={false} compass={false}>
        <Camera
          bounds={[
            Math.min(...lons) - PAD,
            Math.min(...lats) - PAD,
            Math.max(...lons) + PAD,
            Math.max(...lats) + PAD,
          ]}
          padding={{ top: 30, right: 30, bottom: 30, left: 30 }}
          duration={400}
        />
        {cars.map((c) => (
          <Marker key={c.id} lngLat={[c.lon, c.lat]} anchor="bottom">
            <View style={styles.tag}>
              <Text style={styles.tagText}>{c.title}</Text>
            </View>
          </Marker>
        ))}
      </Map>
    </View>
  )
}

const styles = StyleSheet.create({
  box: {
    height: 240,
    borderRadius: 12,
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: colors.border,
  },
  map: { flex: 1 },
  tag: {
    backgroundColor: colors.primary,
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderWidth: 2,
    borderColor: '#fff',
  },
  tagText: { color: '#fff', fontSize: 13, fontWeight: '700' },
})
