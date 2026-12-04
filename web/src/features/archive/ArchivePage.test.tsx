import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderWithQuery, routeFetch } from '../../test/helpers'
import { ArchivePage } from './ArchivePage'

const totals = { trips: 2, done: 1, cancelled: 1, not_marked: 0, people_planned: 3, people_came: 2, distance_km: 25.1 }
const trip = {
  shift_date: '2026-12-01', run_id: 'r1', label: 'Алма#1', venue_id: 'v1', venue_name: 'Алма', driver_id: 'd1',
  driver_name: 'Ержан', car: 'Toyota Camry, белый, 777 HWY 02', meeting_at: '2026-12-01T18:00:00Z', distance_m: 10800,
  step: 'done', heading_at: null, arrived_at: '2026-12-01T17:55:00Z', departed_at: '2026-12-01T18:03:00Z',
  finished_at: '2026-12-01T18:40:00Z', by_admin: true,
  people: [{ item_id: 'a', full_name: 'Асель', came: true }, { item_id: 'b', full_name: 'Болат', came: false }],
}

function open() {
  const mock = routeFetch({
    'GET /venues': { items: [{ id: 'v1', name: 'Алма' }], total: 1 },
    'GET /drivers': { items: [{ id: 'd1', full_name: 'Ержан' }], total: 1 },
    'GET /archive/trips': [trip],
    'GET /archive/summary': { total: totals, drivers: [{ ...totals, driver_id: 'd1', full_name: 'Ержан' }], venues: [] },
    'GET /archive/export.xlsx': () => new Response(new Blob(['x'])),
  })
  renderWithQuery(<ArchivePage />)
  return mock
}

describe('ArchivePage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows what happened, filters and totals', async () => {
    const mock = open()
    expect(await screen.findByText('завершён')).toBeInTheDocument()
    expect(screen.getByText('завершил админ')).toBeInTheDocument()
    expect(screen.getByText('на месте 22:55, поехал 23:03, завершил 23:40')).toBeInTheDocument()
    expect(screen.getByText(/✗ Болат/)).toBeInTheDocument()
    expect(screen.getByText('2 / 3')).toBeInTheDocument()
    await screen.findByRole('option', { name: 'Ержан' })
    await userEvent.selectOptions(screen.getByLabelText('Водитель'), 'd1')
    await waitFor(() =>
      expect(mock.mock.calls.some(([u]) => String(u).includes('/archive/trips') && String(u).includes('driver_id=d1'))).toBe(true),
    )
    await userEvent.click(screen.getByRole('tab', { name: 'По водителям' }))
    expect(screen.getAllByText('Ержан').length).toBeGreaterThan(0)
  })

  it('downloads Excel for the chosen period', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x')
    URL.revokeObjectURL = vi.fn()
    const mock = open()
    await screen.findByText('завершён')
    await userEvent.click(screen.getByRole('button', { name: 'Выгрузить в Excel' }))
    await waitFor(() => expect(mock.mock.calls.some(([u]) => String(u).includes('/archive/export.xlsx?from='))).toBe(true))
  })
})
