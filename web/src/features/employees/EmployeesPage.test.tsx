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

  it('imports only the valid rows of an Excel file', async () => {
    const row = (n: number, ok: boolean) => ({
      row: n,
      venue_name: 'Мега',
      full_name: `Имя ${n}`,
      phone: '+77015551234',
      venue_id: 'v1',
      employee: ok ? { full_name: `Имя ${n}` } : null,
      errors: ok ? [] : ['Нет адреса'],
      warnings: [],
    })
    const fetchMock = routeFetch({
      'GET /venues': venues,
      'GET /employees': { items: [], total: 0 },
      'POST /employees/import/preview': { rows: [row(2, true), row(3, false)], ready: 1 },
      'POST /employees/import': { created: 1 },
    })
    renderWithQuery(<EmployeesPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Загрузить из Excel' }))
    await userEvent.upload(screen.getByLabelText('Файл Excel'), new File(['x'], 'a.xlsx'))
    expect(await screen.findByText('Нет адреса')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Добавить: 1' }))
    expect(await screen.findByText('Добавлено сотрудников: 1')).toBeInTheDocument()
    const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/employees/import'))
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      rows: [{ venue_id: 'v1', employee: { full_name: 'Имя 2' } }],
    })
  })
})
