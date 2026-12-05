import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { MapCircle, MapMarker } from '../../components/MapView'
import { json, renderWithQuery, routeFetch, sentBody } from '../../test/helpers'
import { RoadMapPage } from './RoadMapPage'

// Карта в jsdom не рисуется: показываем, что ей передали, и даём «кликнуть».
let clicks = [
  { lat: 43.235, lon: 76.92 },
  { lat: 43.24, lon: 76.95 },
]
vi.mock('../../components/MapView', () => ({
  MapView: (props: {
    circles: MapCircle[]
    markers: MapMarker[]
    line: unknown[] | null
    onClick: (p: { lat: number; lon: number }) => void
  }) => (
    <div>
      <span data-testid="circles">{props.circles.map((c) => (c.draft ? 'черновик' : c.id)).join(',')}</span>
      <span data-testid="markers">{props.markers.map((m) => m.label).join(',')}</span>
      <span data-testid="line">{props.line ? props.line.length : 0}</span>
      <button type="button" onClick={() => props.onClick(clicks.shift() ?? { lat: 43.2, lon: 76.9 })}>
        клик по карте
      </button>
    </div>
  ),
}))

const closure = {
  id: 'c1',
  center: { lat: 43.23, lon: 76.91 },
  radius_m: 50,
  reason: 'ремонт',
  source: 'company_admin',
  starts_at: '2026-11-28T18:00:00Z',
  ends_at: '2026-11-29T03:00:00Z',
  ended_at: null,
  active: true,
  created_by_name: 'Диспетчер',
}
const status = { available: true, version: '3.9.3', map_date: '2026-11-28', active_closures: 1 }

describe('RoadMapPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    clicks = [
      { lat: 43.235, lon: 76.92 },
      { lat: 43.24, lon: 76.95 },
    ]
  })

  it('shows active closures and server status, marks a new closure until morning', async () => {
    const fetchMock = routeFetch({
      'GET /routing/status': status,
      'GET /road-closures': [closure],
      'POST /road-closures': json(201, { ...closure, id: 'c2' }),
    })
    renderWithQuery(<RoadMapPage />)

    expect(await screen.findByText(/работает, карта от 2026-11-28/)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('circles')).toHaveTextContent('c1'))
    expect(screen.getByText('ремонт')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'клик по карте' }))
    expect(screen.getByTestId('circles')).toHaveTextContent('c1,черновик')
    const form = screen.getByRole('form', { name: 'Новое перекрытие' })
    expect(within(form).getByLabelText('До утра (08:00)')).toBeChecked()
    await userEvent.selectOptions(within(form).getByLabelText('Радиус'), '100')
    await userEvent.type(within(form).getByLabelText('Причина'), 'ДТП')
    await userEvent.click(within(form).getByRole('button', { name: 'Отметить перекрытие' }))

    await waitFor(() => expect(screen.queryByRole('form')).not.toBeInTheDocument())
    expect(sentBody(fetchMock, 'POST /road-closures')).toEqual({
      center: { lat: 43.235, lon: 76.92 },
      radius_m: 100,
      reason: 'ДТП',
      until: 'morning',
      ends_at: null,
    })
  })

  it('"for several days" sends the end of the chosen day in Almaty', async () => {
    const fetchMock = routeFetch({
      'GET /routing/status': status,
      'GET /road-closures': [],
      'POST /road-closures': json(201, closure),
    })
    renderWithQuery(<RoadMapPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'клик по карте' }))

    const form = screen.getByRole('form')
    await userEvent.type(within(form).getByLabelText('Причина'), 'ремонт моста')
    await userEvent.click(within(form).getByLabelText('На несколько дней'))
    const date = within(form).getByLabelText('До какого дня')
    await userEvent.clear(date)
    await userEvent.type(date, '2030-12-05') // далеко в будущем: форма разрешает только с завтрашнего дня
    await userEvent.click(within(form).getByRole('button', { name: 'Отметить перекрытие' }))

    await waitFor(() =>
      expect(sentBody(fetchMock, 'POST /road-closures')).toMatchObject({
        until: 'date',
        ends_at: '2030-12-05T18:59:00.000Z',
      }),
    )
  })

  it('ends a closure after confirmation', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const fetchMock = routeFetch({
      'GET /routing/status': status,
      'GET /road-closures': [closure],
      'POST /road-closures/c1/end': { ...closure, active: false },
    })
    renderWithQuery(<RoadMapPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Снять' }))

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/road-closures/c1/end'))).toBe(true),
    )
  })

  it('route check: clicks become A, B and the route is drawn with time and km', async () => {
    const fetchMock = routeFetch({
      'GET /routing/status': status,
      'GET /road-closures': [closure],
      'POST /routing/route': {
        duration_s: 860,
        distance_m: 8450,
        legs: [{ duration_s: 860, distance_m: 8450 }],
        geometry: '_izlhA~rlgdF_izlhA~rlgdF',
        closures_considered: 1,
      },
    })
    renderWithQuery(<RoadMapPage />)

    await userEvent.click(await screen.findByRole('tab', { name: 'Проверить маршрут' }))
    await userEvent.click(screen.getByRole('button', { name: 'клик по карте' }))
    await userEvent.click(screen.getByRole('button', { name: 'клик по карте' }))

    expect(screen.getByTestId('markers')).toHaveTextContent('A,B')
    expect(await screen.findByText('Всего: 14 мин · 8,5 км')).toBeInTheDocument()
    expect(screen.getByText('Учтено перекрытий: 1')).toBeInTheDocument()
    expect(screen.getByTestId('line')).toHaveTextContent('2')
    expect(sentBody(fetchMock, 'POST /routing/route')).toEqual({
      points: [
        { lat: 43.235, lon: 76.92 },
        { lat: 43.24, lon: 76.95 },
      ],
    })
  })

  it('server down: clear banner and the route error is shown', async () => {
    routeFetch({
      'GET /routing/status': { ...status, available: false },
      'GET /road-closures': [],
      'POST /routing/route': json(503, {
        error: { code: 'routing_unavailable', message: 'Сервер маршрутов недоступен' },
      }),
    })
    renderWithQuery(<RoadMapPage />)

    expect(await screen.findByText(/Сервер маршрутов недоступен — расчёт/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: 'Проверить маршрут' }))
    await userEvent.click(screen.getByRole('button', { name: 'клик по карте' }))
    await userEvent.click(screen.getByRole('button', { name: 'клик по карте' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('недоступен')
  })
})
