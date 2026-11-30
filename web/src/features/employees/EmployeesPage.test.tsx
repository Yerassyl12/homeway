import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderWithQuery, routeFetch, sentBody } from '../../test/helpers'
import { EmployeesPage } from './EmployeesPage'

vi.mock('../../components/MapPicker', async () => ({
  MapPicker: (await import('../../test/mapMock')).MapPickerMock,
}))

const employee = {
  id: 'e1',
  venue_id: 'v1',
  venue_name: 'Мега',
  full_name: 'Асель',
  phone: '+77015551234',
  position: 'зал',
  home: { lat: 43.26, lon: 76.92 },
  home_note: '3-й подъезд',
  location_source: '2gis_link',
  source_link: 'https://2gis.kz/x',
  is_active: true,
  created_at: '',
  updated_at: '',
}
const venues = { items: [{ id: 'v1', name: 'Мега' }, { id: 'v2', name: 'Алма' }], total: 2 }

describe('EmployeesPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('filters by venue', async () => {
    const fetchMock = routeFetch({ 'GET /venues': venues, 'GET /employees': { items: [employee], total: 1 } })
    renderWithQuery(<EmployeesPage />)

    expect(await screen.findByText('Асель')).toBeInTheDocument()
    expect(screen.getByText('+7 (701) 555-12-34')).toBeInTheDocument()
    await screen.findByRole('option', { name: 'Алма' })
    await userEvent.selectOptions(screen.getByLabelText('Заведение'), 'v2')

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url).includes('venue_id=v2'))).toBe(true),
    )
  })

  it('opens with the venue from the address', async () => {
    const fetchMock = routeFetch({ 'GET /venues': venues, 'GET /employees': { items: [], total: 0 } })
    renderWithQuery(<EmployeesPage />, '/employees?venue=v2')

    await screen.findByRole('option', { name: 'Алма' })
    expect(screen.getByLabelText('Заведение')).toHaveValue('v2')
    const urls = fetchMock.mock.calls.map(([url]) => String(url)).filter((u) => u.includes('/employees'))
    expect(urls.every((u) => u.includes('venue_id=v2'))).toBe(true)
    await userEvent.click(screen.getByRole('button', { name: 'Добавить сотрудника' }))
    expect(within(screen.getByRole('dialog')).getByLabelText('Заведение')).toHaveValue('v2')
  })

  it('creates an employee in the chosen venue with a normalized phone mask', async () => {
    const fetchMock = routeFetch({
      'GET /venues': venues,
      'GET /employees': { items: [], total: 0 },
      'POST /venues/v2/employees': employee,
    })
    renderWithQuery(<EmployeesPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Добавить сотрудника' }))
    const dialog = screen.getByRole('dialog')
    await within(dialog).findByRole('option', { name: 'Алма' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Заведение'), 'v2')
    await userEvent.type(within(dialog).getByLabelText('Имя'), 'Данияр')
    await userEvent.type(within(dialog).getByLabelText('Телефон'), '87019998877')
    await userEvent.click(within(dialog).getByRole('button', { name: 'клик по карте' }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Сохранить' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(sentBody(fetchMock, 'POST /venues/v2/employees')).toEqual({
      full_name: 'Данияр',
      phone: '+7 (701) 999-88-77',
      position: null,
      home: { point: { lat: 43.25, lon: 76.9 }, source: 'map_pin', link: null },
      home_note: null,
    })
  })

  it('editing does not offer to change the venue', async () => {
    routeFetch({ 'GET /venues': venues, 'GET /employees': { items: [employee], total: 1 } })
    renderWithQuery(<EmployeesPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Изменить' }))

    const dialog = screen.getByRole('dialog')
    expect(within(dialog).queryByRole('combobox', { name: 'Заведение' })).not.toBeInTheDocument()
    expect(within(dialog).getByText('Мега')).toBeInTheDocument()
    expect(within(dialog).getByTestId('marker')).toHaveTextContent('43.26,76.92')
  })
})
