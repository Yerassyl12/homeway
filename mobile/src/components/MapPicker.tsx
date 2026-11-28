import { useEffect, useRef } from 'react'
import { StyleSheet, View } from 'react-native'
import MapView, { Marker, type LatLng } from 'react-native-maps'
import { ALMATY, type Point } from '../api/geo'
import { colors } from './ui'

const CITY = { latitudeDelta: 0.25, longitudeDelta: 0.25 }
const STREET = { latitudeDelta: 0.006, longitudeDelta: 0.006 }

function toPoint(c: LatLng): Point {
  return { lat: Math.round(c.latitude * 1e6) / 1e6, lon: Math.round(c.longitude * 1e6) / 1e6 }
}

/**
 * Карта с одной точкой (Apple Maps на iPhone, Google Maps на Android — встроены в Expo Go).
 * С onChange точку можно поставить нажатием или перетащить.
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
  const map = useRef<MapView>(null)

  useEffect(() => {
    if (point) {
      map.current?.animateToRegion(
        { latitude: point.lat, longitude: point.lon, ...STREET },
        400,
      )
    }
  }, [point])

  return (
    <View style={[styles.frame, { height }]}>
      <MapView
        ref={map}
        style={StyleSheet.absoluteFill}
        initialRegion={{
          latitude: point?.lat ?? ALMATY.lat,
          longitude: point?.lon ?? ALMATY.lon,
          ...(point ? STREET : CITY),
        }}
        onPress={onChange ? (e) => onChange(toPoint(e.nativeEvent.coordinate)) : undefined}
        scrollEnabled
        rotateEnabled={false}
        pitchEnabled={false}
        toolbarEnabled={false}
      >
        {point && (
          <Marker
            coordinate={{ latitude: point.lat, longitude: point.lon }}
            draggable={Boolean(onChange)}
            onDragEnd={(e) => onChange?.(toPoint(e.nativeEvent.coordinate))}
            pinColor={colors.primary}
          />
        )}
      </MapView>
    </View>
  )
}

const styles = StyleSheet.create({
  frame: {
    borderRadius: 12,
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: '#eef1f4',
  },
})
