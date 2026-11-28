import { formatPhoneInput, isCompletePhone } from '../lib/phone'

describe('formatPhoneInput', () => {
  it.each([
    ['87011234567', '+7 (701) 123-45-67'],
    ['+7 701 123 45 67', '+7 (701) 123-45-67'],
    ['7011234567', '+7 (701) 123-45-67'],
    ['', ''],
  ])('%s → %s', (raw, expected) => {
    expect(formatPhoneInput(raw)).toBe(expected)
  })

  it('builds the mask while typing from 8 or from 7', () => {
    for (const keys of ['87011234567', '7011234567']) {
      let value = ''
      for (const key of keys) value = formatPhoneInput(value + key)
      expect(value).toBe('+7 (701) 123-45-67')
      expect(isCompletePhone(value)).toBe(true)
    }
  })
})

describe('formatPhoneInput backspace', () => {
  it('erases the whole number one key at a time', () => {
    let value = '+7 (701) 123-45-67'
    for (let i = 0; i < 30 && value; i++) value = formatPhoneInput(value.slice(0, -1), value)
    expect(value).toBe('')
  })
})
