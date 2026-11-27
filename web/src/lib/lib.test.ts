import { describe, expect, it } from 'vitest'
import { formatPhoneInput, isCompletePhone, prettyPhone } from './phone'
import { almatyDayStartUtc, almatyNextDayStartUtc, formatAlmaty } from './time'

describe('formatPhoneInput', () => {
  it.each([
    ['87011234567', '+7 (701) 123-45-67'],
    ['+7 701 123 45 67', '+7 (701) 123-45-67'],
    ['7011234567', '+7 (701) 123-45-67'],
    ['8701', '+7 (701)'],
    ['870112', '+7 (701) 12'],
    ['', ''],
    ['abc', ''],
    ['870112345678999', '+7 (701) 123-45-67'],
  ])('%s → %s', (raw, expected) => {
    expect(formatPhoneInput(raw)).toBe(expected)
  })

  it('typing digit by digit builds the mask (each keystroke re-feeds the formatted value)', () => {
    for (const first of ['8', '7']) {
      let value = ''
      for (const key of first === '8' ? '87011234567' : '7011234567') {
        value = formatPhoneInput(value + key)
      }
      expect(value).toBe('+7 (701) 123-45-67')
    }
  })

  it('backspace can clear the field', () => {
    expect(formatPhoneInput('+7 (')).toBe('+7')
    expect(formatPhoneInput('+')).toBe('')
  })

  it('knows when the number is complete', () => {
    expect(isCompletePhone('+7 (701) 123-45-67')).toBe(true)
    expect(isCompletePhone('+7 (701) 123-45')).toBe(false)
  })

  it('pretty-prints E.164', () => {
    expect(prettyPhone('+77011234567')).toBe('+7 (701) 123-45-67')
  })
})

describe('Almaty time', () => {
  it('shows UTC time as Almaty (UTC+5)', () => {
    expect(formatAlmaty('2026-11-27T19:30:00Z')).toBe('28.11.2026, 00:30:00')
  })

  it('converts an Almaty day into a UTC range', () => {
    expect(almatyDayStartUtc('2026-11-27')).toBe('2026-11-26T19:00:00.000Z')
    expect(almatyNextDayStartUtc('2026-11-27')).toBe('2026-11-27T19:00:00.000Z')
  })
})
