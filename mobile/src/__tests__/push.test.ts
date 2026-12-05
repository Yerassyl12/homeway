import { screenFor } from '../features/push/logic'

describe('push: which screen a tap opens', () => {
  it('driver → plan, venue admin → shift', () => {
    expect(screenFor('driver', { screen: 'plan' })).toBe('/driver/plan')
    expect(screenFor('venue_admin', { screen: 'shift' })).toBe('/venue/shift')
  })
  it('wrong role, unknown screen or no data → stay', () => {
    expect(screenFor('driver', { screen: 'shift' })).toBeNull()
    expect(screenFor('venue_admin', { screen: 'plan' })).toBeNull()
    expect(screenFor(undefined, null)).toBeNull()
    expect(screenFor('driver', {})).toBeNull()
  })
})
