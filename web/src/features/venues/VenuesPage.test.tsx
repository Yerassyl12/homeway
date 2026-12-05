import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { json, renderWithQuery, routeFetch, sentBody } from '../../test/helpers'
import { VenuesPage } from './VenuesPage'

vi.mock('../../components/MapPicker', async () => ({
  MapPicker: (await import('../../test/mapMock')).MapPickerMock,
}))

const venue = {
  id: 'v1',
  name: 'Мега Парк',
  kind: 'mall',
  address_text: 'ул. Макатаева 127',
  pickup: { lat: 43.26, lon: 76.93 },
  pickup_note: 'вход со двора',
  is_active: true,
  admins: [],
  employees_count: 12,
  created_at: '2026-11-28T10:00:00Z',
  updated_at: '2026-11-28T10:00:00Z',
}
const admin = {
  id: 'a1',
  phone: '+77010000001',
  full_name: 'Айгерим',
  role: 'venue_admin',
  is_active: true,
  must_change_password: false,
  created_at: '',
  last_login_at: null,
}

describe('VenuesPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('lists venues and flags those without an admin', async () => {
    routeFetch({ 'GET /venues': { items: [venue], total: 1 } })

    renderWithQuery(<VenuesPage />)

    const row = (await screen.findByText('Мега Парк')).closest('tr')!
    expect(within(row).getByText('ТЦ')).toBeInTheDocument()
    expect(within(row).getByText('нет админа')).toBeInTheDocument()
    expect(within(row).getByText('12')).toBeInTheDocument()
    expect(within(row).getByRole('link', { name: 'Сотрудники' })).toHaveAttribute(
      'href',
      '/employees?venue=v1',
    )
  })

  it('creates a venue with a point from a 2GIS link and assigns an admin', async () => {
    const fetchMock = routeFetch({
      'GET /venues': { items: [], total: 0 },
      'GET /users': { items: [admin], total: 1 },
      'POST /geo/parse': { lat: 43.252993, lon: 76.924711, source: '2gis_link', link: 'l', approximate: false },
      'POST /venues': (body: unknown) => json(201, { ...venue, ...(body as object), id: 'new' }),
      'PUT /venues/new/admins': { ...venue, id: 'new' },
    })
    renderWithQuery(<VenuesPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Добавить заведение' }))
    const dialog = screen.getByRole('dialog')
    const save = within(dialog).getByRole('button', { name: 'Сохранить' })
    expect(save).toBeDisabled()

    await userEvent.type(within(dialog).getByLabelText('Название'), 'Ресторан Алма')
    await userEvent.type(within(dialog).getByLabelText('Адрес'), 'пр. Достык 5')
    await userEvent.click(within(dialog).getByPlaceholderText(/вставьте ссылку 2GIS/))
    await userEvent.paste('https://go.2gis.com/RRbPt')
    await waitFor(() => expect(screen.getByTestId('marker')).toHaveTextContent('43.252993,76.924711'))
    await userEvent.click(await within(dialog).findByLabelText(/Айгерим/))
    await userEvent.click(save)

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(sentBody(fetchMock, 'POST /venues')).toEqual({
      name: 'Ресторан Алма',
      kind: 'restaurant',
      address_text: 'пр. Достык 5',
      pickup: { lat: 43.252993, lon: 76.924711 },
      pickup_note: null,
    })
    expect(sentBody(fetchMock, 'PUT /venues/new/admins')).toEqual({ user_ids: ['a1'] })
  })

  it('shows a point error next to the map', async () => {
    routeFetch({
      'GET /venues': { items: [venue], total: 1 },
      'GET /users': { items: [], total: 0 },
      'PATCH /venues/v1': json(422, {
        error: { code: 'point_outside_service_area', message: 'Точка вне зоны обслуживания' },
      }),
    })
    renderWithQuery(<VenuesPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Изменить' }))
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('вне зоны')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})
