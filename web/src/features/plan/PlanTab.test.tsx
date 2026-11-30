import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { json, renderWithQuery, routeFetch, sentBody } from '../../test/helpers'
import { PlanTab } from './PlanTab'

const D = '2026-11-30'
const trip = {
  id: 't1', label: 'Алма#1', venue_name: 'Алма', driver_id: 'd1',
  arrive_at: '2026-11-30T17:55:00Z', ready_at: '2026-11-30T18:00:00Z', end_at: '2026-11-30T18:40:00Z',
  distance_m: 8450, stops: [{ item_id: 'i1', full_name: 'Асель', eta: '2026-11-30T18:40:00Z' }],
}
const driver = { driver_id: 'd1', full_name: 'Ержан', promised: 2, target: null, trips_count: 1, venues: [], trips: [trip] }
const draft = {
  id: 'p1', kind: 'final', status: 'draft', version: 1, built_at: '', published_at: null, outdated: false, can_rebuild: true, edits: 0,
  warnings: ['Рейс Мега#1 остался без водителя'], drivers: [driver],
  uncovered: [{ ...trip, id: 't2', label: 'Мега#1', driver_id: null }],
}
const published = { ...draft, status: 'published', published_at: '2026-11-30T16:30:00Z' }
const posted = (mock: ReturnType<typeof routeFetch>, path: string) =>
  mock.mock.calls.some(([url, init]) => init?.method === 'POST' && String(url).endsWith(path))

describe('PlanTab', () => {
  beforeEach(() => vi.spyOn(window, 'confirm').mockReturnValue(true))
  afterEach(() => vi.unstubAllGlobals())

  it('no plan yet: offers to build', async () => {
    const mock = routeFetch({
      [`GET /shifts/${D}/plan`]: () => json(404, { error: { code: 'plan_not_found', message: '' } }),
      [`POST /shifts/${D}/plans/preliminary`]: draft,
    })
    renderWithQuery(<PlanTab date={D} />)
    expect(await screen.findByText(/Плана ещё нет/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Построить предварительный' }))
    await waitFor(() => expect(posted(mock, '/plans/preliminary')).toBe(true))
  })

  it('preliminary: how many trips and from which venues', async () => {
    const d = { ...driver, trips: [], trips_count: 3, venues: [{ venue_id: 'a', venue_name: 'Алма', trips: 3 }] }
    routeFetch({ [`GET /shifts/${D}/plan`]: { ...draft, kind: 'preliminary', drivers: [d], uncovered: [] } })
    renderWithQuery(<PlanTab date={D} />)
    expect(await screen.findByText('Алма × 3')).toBeInTheDocument()
  })

  it('draft: trips, warnings, uncovered, publish', async () => {
    const mock = routeFetch({ [`GET /shifts/${D}/plan`]: draft, 'POST /plans/p1/publish': published })
    renderWithQuery(<PlanTab date={D} />)

    const row = (await screen.findByText('Ержан')).closest('tr')!
    expect(within(row).getByText('22:55–23:40 Алма#1')).toBeInTheDocument()
    expect(within(row).getByText('Асель 23:40')).toBeInTheDocument()
    expect(within(row).getByText('обещано 2')).toBeInTheDocument()
    expect(screen.getByText('Рейсы без водителя (1)')).toBeInTheDocument()
    expect(screen.getByText('Рейс Мега#1 остался без водителя')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Никто не вышел' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Опубликовать' }))
    await waitFor(() => expect(sentBody(mock, 'POST /plans/p1/publish')).toEqual({ force: false }))
  })

  it('outdated draft cannot be published', async () => {
    routeFetch({ [`GET /shifts/${D}/plan`]: { ...draft, outdated: true } })
    renderWithQuery(<PlanTab date={D} />)
    expect(await screen.findByRole('button', { name: 'Опубликовать' })).toBeDisabled()
    expect(screen.getByText(/план устарел/)).toBeInTheDocument()
  })

  it('published and changed: shows advice and applies it', async () => {
    const mock = routeFetch({
      [`GET /shifts/${D}/plan`]: { ...published, outdated: true },
      [`GET /shifts/${D}/recommendations`]: [
        { id: 'r1', title: 'Водители не теряют рейсы', effects: ['Водителю Самат (2 → 3) — рейс Алма#2'], uncovered: 0 },
      ],
      'POST /recommendations/r1/apply': published,
    })
    renderWithQuery(<PlanTab date={D} />)
    expect(await screen.findByText('Водителю Самат (2 → 3) — рейс Алма#2')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Применить' }))
    await waitFor(() => expect(posted(mock, '/recommendations/r1/apply')).toBe(true))
  })

  it('nobody came: server error is shown', async () => {
    routeFetch({
      [`GET /shifts/${D}/plan`]: published,
      'POST /plan-trips/t1/nobody-came': () =>
        json(409, { error: { code: 'too_early', message: 'Время выхода ещё не наступило' } }),
    })
    renderWithQuery(<PlanTab date={D} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Никто не вышел' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('ещё не наступило')
  })
})
