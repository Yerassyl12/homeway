import { StyleSheet, View } from 'react-native'
import { Camera, Map, Marker, type LngLat } from '@maplibre/maplibre-react-native'
import { ALMATY, type Point } from '../api/geo'
import { MAP_STYLE_URL } from './mapStyle'
import { colors } from './ui'

const CITY_ZOOM = 11
const STREET_ZOOM = 16

function toPoint([lon, lat]: LngLat): Point {
  return { lat: Math.round(lat * 1e6) / 1e6, lon: Math.round(lon * 1e6) / 1e6 }
}

/**
 * Карта с одной точкой (MapLibre + OpenFreeMap: работает в своём приложении без ключа Google).
 * С onChange точку ставят нажатием на карту.
 */
export function MapPicker({
  point,
  onChange,
  height = 260,
}: {
  point: Point | null
  onChange?: (point: Point) => void
  height?: number
}) {
  const at = point ?? ALMATY
  return (
    <View style={[styles.frame, { height }]}>
      <Map
        style={StyleSheet.absoluteFill}
        mapStyle={MAP_STYLE_URL}
        onPress={onChange ? (e) => onChange(toPoint(e.nativeEvent.lngLat)) : undefined}
        logo={false}
        compass={false}
      >
        {/* Камера идёт за точкой: нашли по ссылке 2GIS — карта показывает дом. */}
        <Camera
          center={[at.lon, at.lat]}
          zoom={point ? STREET_ZOOM : CITY_ZOOM}
          duration={400}
        />
        {point && (
          <Marker lngLat={[point.lon, point.lat]} anchor="bottom">
            <View style={styles.pin} />
          </Marker>
        )}
      </Map>
    </View>
  )
}

const styles = StyleSheet.create({
  frame: {
    borderRadius: 12,
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: colors.border,
  },
  pin: {
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: colors.primary,
    borderWidth: 3,
    borderColor: '#fff',
  },
})
