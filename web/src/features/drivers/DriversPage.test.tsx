import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { json, renderWithQuery, routeFetch, sentBody } from '../../test/helpers'
import { DriversPage } from './DriversPage'

vi.mock('../../components/MapPicker', async () => ({
  MapPicker: (await import('../../test/mapMock')).MapPickerMock,
}))

const bare = {
  id: 'd1',
  full_name: 'Ержан',
  phone: '+77010000003',
  is_active: true,
  home: null,
  home_note: null,
  location_source: null,
  source_link: null,
  notes: null,
  preferred_venues: [],
  vehicle: null,
  complete: false,
}
const vehicle = {
  id: 'car1',
  plate: '123ABC02',
  plate_display: '123 ABC 02',
  make_model: 'Toyota Alphard',
  color: 'белый',
  seats: 6,
  has_photo: false,
  updated_at: '2026-11-28T10:00:00Z',
}
const venues = { items: [{ id: 'v1', name: 'Мега' }], total: 1 }

describe('DriversPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows what each driver is missing', async () => {
    routeFetch({
      'GET /drivers': {
        items: [bare, { ...bare, id: 'd2', full_name: 'Готовый', home: { lat: 43.2, lon: 76.9 }, vehicle, complete: true }],
        total: 2,
      },
    })

    renderWithQuery(<DriversPage />)

    const row = (await screen.findByText('Ержан')).closest('tr')!
    expect(within(row).getByText('нет дома, нет машины')).toBeInTheDocument()
    const ready = screen.getByText('Готовый').closest('tr')!
    expect(within(ready).getByText('123 ABC 02')).toBeInTheDocument()
    expect(within(ready).getByText('готов')).toBeInTheDocument()
  })

  it('"Добавить водителя": name and phone → temporary password → the new driver card opens', async () => {
    const fetchMock = routeFetch({
      'GET /drivers': { items: [], total: 0 },
      'GET /venues': venues,
      'POST /users': () =>
        json(201, {
          user: { id: 'n1', full_name: 'Новый', phone: '+77011112233', role: 'driver', is_active: true },
          temp_password: 'Temp-1234',
        }),
    })
    renderWithQuery(<DriversPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Добавить водителя' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).queryByLabelText('Роль')).not.toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText('Имя'), 'Новый')
    await userEvent.type(within(dialog).getByLabelText('Телефон'), '7011112233')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Создать' }))
    expect(await screen.findByText('Temp-1234')).toBeInTheDocument()
    expect(sentBody(fetchMock, 'POST /users')).toMatchObject({ full_name: 'Новый', role: 'driver' })
    await userEvent.click(screen.getByRole('button', { name: 'Я передал пароль, закрыть' }))
    expect(await screen.findByRole('dialog')).toHaveTextContent('Новый')
  })

  it('each driver has "Изменить" and "Удалить"; delete asks first and keeps history', async () => {
    let items = [bare, { ...bare, id: 'd2', full_name: 'Самат' }]
    const fetchMock = routeFetch({
      'GET /drivers': () => json(200, { items, total: items.length }),
      'POST /users/d1/deactivate': () => {
        items = items.filter((d) => d.id !== 'd1')
        return { id: 'd1', is_active: false }
      },
    })
    renderWithQuery(<DriversPage />)
    const row = (await screen.findByText('Ержан')).closest('tr')!
    expect(within(row).getByRole('button', { name: 'Изменить' })).toBeInTheDocument()

    vi.stubGlobal('confirm', vi.fn(() => false))
    await userEvent.click(within(row).getByRole('button', { name: 'Удалить' }))
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes('deactivate'))).toBe(false)

    vi.stubGlobal('confirm', vi.fn(() => true))
    await userEvent.click(within(row).getByRole('button', { name: 'Удалить' }))
    await waitFor(() => expect(screen.queryByText('Ержан')).not.toBeInTheDocument())
    expect(screen.getByText('Самат')).toBeInTheDocument()
  })

  it('fills home, preferred venue and vehicle in one save', async () => {
    const withAll = { ...bare, home: { lat: 43.25, lon: 76.9 }, preferred_venues: [venues.items[0]], vehicle, complete: true }
    const fetchMock = routeFetch({
      'GET /drivers': { items: [bare], total: 1 },
      'GET /venues': venues,
      'GET /drivers/d1/assignment': { driver_id: 'd1', assigned: false, venue_ids: [], daily_trips: null, note: null },
      'PUT /drivers/d1/profile': { ...withAll, vehicle: null },
      'PUT /drivers/d1/vehicle': withAll,
    })
    renderWithQuery(<DriversPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Изменить' }))
    const card = screen.getByRole('dialog')
    expect(within(card).getByLabelText('Фото машины')).toBeDisabled()
    await userEvent.click(within(card).getByRole('button', { name: 'клик по карте' }))
    await userEvent.click(await within(card).findByLabelText('Мега'))
    await userEvent.type(within(card).getByLabelText('Госномер'), '123 abc 02')
    expect(within(card).getByRole('button', { name: 'Сохранить' })).toBeDisabled()
    await userEvent.type(within(card).getByLabelText('Марка и модель'), 'Toyota Alphard')
    await userEvent.type(within(card).getByLabelText('Цвет кузова'), 'белый')
    await userEvent.selectOptions(within(card).getByLabelText('Мест'), '6')
    await userEvent.click(within(card).getByRole('button', { name: 'Сохранить' }))

    expect(await within(card).findByText('Сохранено')).toBeInTheDocument()
    expect(sentBody(fetchMock, 'PUT /drivers/d1/profile')).toEqual({
      home: { point: { lat: 43.25, lon: 76.9 }, source: 'map_pin', link: null },
      home_note: null,
      notes: null,
      preferred_venue_ids: ['v1'],
    })
    expect(sentBody(fetchMock, 'PUT /drivers/d1/vehicle')).toEqual({
      plate: '123 abc 02',
      make_model: 'Toyota Alphard',
      color: 'белый',
      seats: 6,
    })
    await waitFor(() => expect(within(card).getByLabelText('Госномер')).toHaveValue('123 ABC 02'))
    expect(within(card).getByLabelText('Фото машины')).toBeEnabled()
  })

  it('uploads a photo as multipart and shows server errors', async () => {
    const fetchMock = routeFetch({
      'GET /drivers': { items: [{ ...bare, vehicle }], total: 1 },
      'GET /venues': venues,
      'GET /drivers/d1/assignment': { driver_id: 'd1', assigned: false, venue_ids: [], daily_trips: null, note: null },
      'PUT /drivers/d1/vehicle/photo': json(422, {
        error: { code: 'invalid_photo', message: 'Это не фото или файл повреждён' },
      }),
    })
    renderWithQuery(<DriversPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Изменить' }))

    const file = new File(['text'], 'car.jpg', { type: 'image/jpeg' })
    await userEvent.upload(screen.getByLabelText('Фото машины'), file)

    expect(await screen.findByRole('alert')).toHaveTextContent('не фото')
    expect(sentBody(fetchMock, 'PUT /drivers/d1/vehicle/photo')).toBeInstanceOf(FormData)
  })

  it('pins a driver to venues with a daily number of trips', async () => {
    const mock = routeFetch({
      'GET /drivers': { items: [{ ...bare, preferred_venues: venues.items }], total: 1 },
      'GET /venues': venues,
      'GET /drivers/d1/assignment': { driver_id: 'd1', assigned: false, venue_ids: ['v1'], daily_trips: null, note: null },
      'PUT /drivers/d1/profile': { ...bare, preferred_venues: venues.items },
      'PUT /drivers/d1/assignment': { driver_id: 'd1', assigned: true, venue_ids: ['v1'], daily_trips: 2, note: null },
    })
    renderWithQuery(<DriversPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Изменить' }))
    const pin = screen.getByLabelText(/Закрепить водителя/)
    await waitFor(() => expect(pin).toBeEnabled())
    await userEvent.click(pin)
    await userEvent.type(screen.getByLabelText('Рейсов в день'), '12')
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }))
    await waitFor(() =>
      expect(sentBody(mock, 'PUT /drivers/d1/assignment')).toEqual({ venue_ids: ['v1'], daily_trips: 12 }),
    )
  })
})
