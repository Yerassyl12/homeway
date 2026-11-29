import { carsFor, isTime, rememberTime, shiftTitle, suggestedTime, timeLeft } from '../features/shift/helpers'

describe('shift helpers', () => {
  it('counts cars by 4 people', () => {
    expect([1, 4, 5, 9, 12].map(carsFor)).toEqual([1, 1, 2, 3, 3])
  })

  it('shows time left until a deadline', () => {
    const now = new Date('2026-11-28T10:45:00Z')
    expect(timeLeft('2026-11-28T13:00:00Z', now)).toBe('2 ч 15 мин')
    expect(timeLeft('2026-11-28T10:55:00Z', now)).toBe('10 мин')
    expect(timeLeft('2026-11-28T10:00:00Z', now)).toBeNull()
  })

  it('formats the shift date and validates time', () => {
    expect(shiftTitle('2026-11-28')).toBe('28 ноября')
    expect(['01:30', '23:00', '9:05'].every(isTime)).toBe(true)
    expect(['24:00', '1:7', 'abc'].some(isTime)).toBe(false)
  })

  it('suggests the last chosen time', () => {
    const quick = ['22:00', '23:00', '00:00']
    expect(suggestedTime(quick)).toBe('23:00')
    rememberTime('00:00')
    expect(suggestedTime(quick)).toBe('00:00')
  })
})
