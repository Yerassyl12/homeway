import { pickVenue } from '../features/employees/venueChoice'
import { toInput, validateEmployee, type EmployeeForm } from '../features/employees/validation'

jest.mock('expo-secure-store', () => ({ getItemAsync: jest.fn(), setItemAsync: jest.fn() }))

const filled: EmployeeForm = {
  fullName: '  Асель  ',
  phone: '+7 (701) 555-12-34',
  position: ' ',
  home: { point: { lat: 43.26, lon: 76.92 }, source: 'map_pin', link: null },
  homeNote: '3-й подъезд ',
}

describe('employee form', () => {
  it('requires a name, a full phone and a home point', () => {
    expect(validateEmployee({ ...filled, fullName: ' ', phone: '+7 (701) 555', home: null })).toEqual({
      fullName: 'Укажите имя',
      phone: 'Укажите телефон полностью',
      home: 'Поставьте точку дома на карте',
    })
    expect(validateEmployee(filled)).toEqual({})
  })

  it('trims text and sends empty optional fields as null', () => {
    expect(toInput(filled)).toEqual({
      full_name: 'Асель',
      phone: '+7 (701) 555-12-34',
      position: null,
      home: filled.home,
      home_note: '3-й подъезд',
    })
  })
})

describe('venue switcher', () => {
  const venues = [
    { id: 'a', name: 'Алма' },
    { id: 'b', name: 'Мега' },
  ]

  it('remembers the last venue while it is still mine', () => {
    expect(pickVenue(venues, 'b')?.id).toBe('b')
    expect(pickVenue(venues, 'removed')?.id).toBe('a')
    expect(pickVenue(venues, null)?.id).toBe('a')
    expect(pickVenue([], 'a')).toBeNull()
  })
})
