import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { json } from '../../test/helpers'
import { StaffPage, type PublicTrip } from './StaffPage'

vi.mock('../../components/MapView', () => ({
  MapView: ({ markers }: { markers: { label: string }[] }) => <p>на карте: {markers[0].label}</p>,
}))

const trip: PublicTrip = {
  status: 'waiting', venue_name: 'Алма', pickup_note: 'служебный вход', meeting_at: '2026-12-01T18:10:00Z',
  arrive_at: '2026-12-01T18:05:00Z', people: ['Асель', 'Болат'], driver_name: 'Ержан', driver_phone: '+77015551234',
  plate: '123 ABC 02', car: 'Toyota Camry', color: 'белый', has_car_photo: true, has_photo: true,
}

function show(body: Response) {
  const fetchMock = vi.fn(async () => body)
  vi.stubGlobal('fetch', fetchMock)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <StaffPage token="tok" />
    </QueryClientProvider>,
  )
  return fetchMock
}

describe('StaffPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows the car, the meeting time, the photo and calls the driver, without logging in', async () => {
    const fetchMock = show(json(200, trip))
    expect(await screen.findByText('Машина на месте — выходите')).toBeInTheDocument()
    expect(screen.getByText('Сбор в 23:10')).toBeInTheDocument()
    expect(screen.getByText('123 ABC 02')).toBeInTheDocument()
    expect(screen.getByText('Toyota Camry, белый')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Где стоит машина' })).toHaveAttribute('src', '/api/v1/public/trips/tok/spot?v=waiting')
    expect(screen.getByRole('link', { name: /Позвонить водителю/ })).toHaveAttribute('href', 'tel:+77015551234')
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit | undefined]
    expect(url).toBe('/api/v1/public/trips/tok')
    expect(init).toBeUndefined() // ни токена, ни cookie
  })

  it('car on the map and minutes to arrive', async () => {
    show(json(200, { ...trip, status: 'heading', has_photo: false, car_lat: 43.3, car_lon: 76.9, eta_min: 7 }))
    expect(await screen.findByText('Приедет примерно через 7 мин')).toBeInTheDocument()
    expect(screen.getByText('на карте: 123 ABC 02')).toBeInTheDocument()
  })

  it('driver on the way', async () => {
    show(json(200, { ...trip, status: 'heading', has_photo: false }))
    expect(await screen.findByText('Будет на месте примерно в 23:05')).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'Где стоит машина' })).not.toBeInTheDocument()
  })

  it.each([
    ['done', 'Рейс завершён'],
    ['removed', 'Этого рейса больше нет'],
  ])('%s: nothing about the driver', async (status, text) => {
    show(json(200, { status, people: [], has_car_photo: false, has_photo: false }))
    expect(await screen.findByText(new RegExp(text))).toBeInTheDocument()
    expect(screen.queryByText(/Водитель/)).not.toBeInTheDocument()
  })

  it('unknown link', async () => {
    show(json(404, { error: { code: 'link_not_found', message: '' } }))
    expect(await screen.findByText('Ссылка не действует')).toBeInTheDocument()
  })
})
