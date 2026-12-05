import { isLinkOrCoords } from '../api/geo'

jest.mock('../api/client', () => ({ api: jest.fn() }))

describe('address field: what the person typed', () => {
  it('a 2GIS link or coordinates go to the link parser', () => {
    expect(isLinkOrCoords('https://go.2gis.com/6Vpix')).toBe(true)
    expect(isLinkOrCoords('  43.262281, 76.922389 ')).toBe(true)
    expect(isLinkOrCoords('43.26 76.92')).toBe(true)
  })
  it('a written address goes to the address search', () => {
    expect(isLinkOrCoords('Панфилова 26')).toBe(false)
    expect(isLinkOrCoords('ул. Абая, 150/230')).toBe(false)
    expect(isLinkOrCoords('мкр Самал-2 58')).toBe(false)
  })
})
