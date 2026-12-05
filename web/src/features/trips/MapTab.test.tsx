import { screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderWithQuery, routeFetch } from '../../test/helpers'
import { MapTab } from './MapTab'
import { age, color, driverInfo, popupContent } from './positions'

vi.mock('./DriversMap', () => ({
  DriversMap: ({ drivers }: { drivers: { id: string; name: string; color: string; status: string }[] }) => (
    <ul aria-label="карта">
      {drivers.map((d) => (
        <li key={d.id} data-color={d.color}>
          {d.name}: {d.status}
        </li>
      ))}
    </ul>
  ),
}))

const D = '2026-12-04'
const p = (id: string, name: string, age_s: number, on_shift = true) => ({
  driver_id: id, full_name: name, lat: 43.25, lon: 76.92, at: '', age_s, on_shift,
})

describe('MapTab', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('cars on the map, what they do, lost GPS in red', async () => {
    routeFetch({
      [`GET /shifts/${D}/positions`]: [p('d1', 'Ержан', 5), p('d2', 'Самат', 300), p('d3', 'Болат', 4000, false)],
      [`GET /shifts/${D}/live`]: {
        runs: [{ driver_id: 'd1', trip_id: 't', run_id: 'r', label: 'Алма#1', step: 'driving', people: [] }],
        alerts: [], not_seen: [],
      },
    })
    renderWithQuery(<MapTab date={D} />)
    expect(await screen.findByText('везёт')).toBeInTheDocument()
    expect(screen.getByText('5 мин назад — GPS пропал')).toBeInTheDocument()
    expect(screen.getByText('смена окончена')).toBeInTheDocument()
    const map = screen.getByRole('list', { name: 'карта' })
    expect(map.querySelectorAll('li')).toHaveLength(3)
    expect(map).toHaveTextContent('Ержан: везёт')
    expect(map).toHaveTextContent('Болат: смена окончена')
  })

  it('popup: one driver with status and trip; several in one place as a list', () => {
    const steps = { driving: 'везёт' }
    const runs = [
      { driver_id: 'd1', label: 'Алма#1', step: 'driving', arrive_at: '2026-12-04T16:55:00Z', people: [{ came: true }, { came: false }, { came: null }] },
    ]
    const one = driverInfo(p('d1', 'Ержан', 5), runs, steps)
    expect(one).toMatchObject({ status: 'везёт', trip: 'Алма#1', tripDetails: 'на точке в 21:55 · пассажиров: 2', lost: false })
    const box = popupContent([one])
    expect(box.textContent).toContain('Ержан')
    expect(box.textContent).toContain('везёт')
    expect(box.textContent).toContain('Рейс Алма#1')
    expect(box.textContent).toContain('Последняя точка: 5 с назад')

    const lost = driverInfo(p('d2', '<b>Самат</b>', 300), runs, steps)
    const many = popupContent([one, lost, driverInfo(p('d3', 'Болат', 9, false), runs, steps)])
    expect(many.textContent).toContain('Здесь 3 водителя:')
    expect(many.textContent).toContain('5 мин назад — GPS пропал')
    expect(many.querySelector('b')).toBeNull() // имя — текст, не разметка
    expect(popupContent([one, one, one, one, one]).textContent).toContain('Здесь 5 водителей:')
  })

  it('colors and ages', () => {
    expect(color(p('a', '', 10))).toBe('#1f6feb')
    expect(color(p('a', '', 121))).toBe('#c93c37')
    expect(color(p('a', '', 10, false))).toBe('#8a94a3')
    expect([age(9), age(61), age(7200)]).toEqual(['9 с назад', '1 мин назад', '2 ч назад'])
  })
})
