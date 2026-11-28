import { describe, expect, it } from 'vitest'
import { circleRing, decodePolyline6, formatDistance, formatDuration } from './geometry'

describe('roadmap geometry', () => {
  it('decodes polyline6 like the server encodes it', () => {
    // Эталон: та же строка проверяется в backend (polyline.encode([(38.5, -120.2)])).
    expect(decodePolyline6('_izlhA~rlgdF')).toEqual([[-120.2, 38.5]])
    expect(decodePolyline6('')).toEqual([])
  })

  it('builds a closed circle of the right radius', () => {
    const ring = circleRing({ lat: 43.24, lon: 76.92 }, 100, 16)
    expect(ring).toHaveLength(17)
    expect(ring[0]).toEqual(ring[16])
    const [lon, lat] = ring[4]
    const dx = (lon - 76.92) * 111_320 * Math.cos((43.24 * Math.PI) / 180)
    const dy = (lat - 43.24) * 111_320
    expect(Math.hypot(dx, dy)).toBeCloseTo(100, 0)
  })

  it('formats time and distance for people', () => {
    expect(formatDuration(14 * 60 + 20)).toBe('14 мин')
    expect(formatDuration(75 * 60)).toBe('1 ч 15 мин')
    expect(formatDistance(850)).toBe('850 м')
    expect(formatDistance(8450)).toBe('8,5 км')
  })
})
