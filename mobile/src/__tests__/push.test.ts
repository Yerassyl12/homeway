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

describe('over-the-air updates', () => {
  it('checks at most once in 5 minutes', () => {
    const { dueCheck } = jest.requireActual('../features/update/OtaBanner') as typeof import('../features/update/OtaBanner')
    expect(dueCheck(0, 1_000)).toBe(true)
    expect(dueCheck(1_000, 1_000 + 4 * 60_000)).toBe(false)
    expect(dueCheck(1_000, 1_000 + 5 * 60_000)).toBe(true)
  })
})
