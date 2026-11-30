import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderWithQuery, routeFetch, sentBody } from '../../test/helpers'
import { todayShift } from './api'
import { LateAnswersNotifier } from './LateAnswersNotifier'
import { ShiftPage } from './ShiftPage'

const D = todayShift()
const summary = {
  shift_date: D,
  answer_deadline: '',
  list_deadline: '',
  venues: [
    { venue_id: 'a', venue_name: 'Алма', answer: 'on_time', needed: true, expected_people: 9, selected: 7, late_changes: 0, answered_at: '2026-11-28T11:00:00Z' },
    { venue_id: 'b', venue_name: 'Мега', answer: 'late', needed: true, expected_people: 4, selected: 0, late_changes: 1, answered_at: '2026-11-28T13:30:00Z' },
    { venue_id: 'c', venue_name: 'Тихий', answer: 'none', needed: null, expected_people: null, selected: 0, late_changes: 0, answered_at: null },
  ],
}
const venueShift = {
  venue_id: 'c', venue_name: 'Тихий', shift_date: D, needed: null, expected_people: null, cars_hint: null,
  answered_late: false, quick_times: ['22:00', '01:00'], items: [],
}

describe('ShiftPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows who answered on time, late and not at all', async () => {
    routeFetch({ [`GET /shifts/${D}`]: summary })
    renderWithQuery(<ShiftPage />)

    const late = (await screen.findByText('Мега')).closest('tr')!
    expect(within(late).getByText('поздно')).toBeInTheDocument()
    expect(within(screen.getByText('Тихий').closest('tr')!).getByText('не ответили')).toBeInTheDocument()
    expect(within(screen.getByText('Алма').closest('tr')!).getByText('нужна, ~9')).toBeInTheDocument()
  })

  it('company admin answers for a silent venue and adds a person', async () => {
    const fetchMock = routeFetch({
      [`GET /shifts/${D}`]: summary,
      [`GET /venues/c/shifts/${D}`]: venueShift,
      'GET /employees': { items: [{ id: 'e1', full_name: 'Асель' }], total: 1 },
      [`PUT /venues/c/shifts/${D}/answer`]: { ...venueShift, needed: true, expected_people: 5 },
      [`POST /venues/c/shifts/${D}/items`]: venueShift,
    })
    renderWithQuery(<ShiftPage />)

    await userEvent.click(within((await screen.findByText('Тихий')).closest('tr')!).getByRole('button', { name: 'Открыть' }))
    const dialog = await screen.findByRole('dialog')
    await userEvent.type(within(dialog).getByLabelText('Человек'), '5')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Нужна' }))
    await waitFor(() => expect(sentBody(fetchMock, `PUT /venues/c/shifts/${D}/answer`)).toEqual({ needed: true, expected_people: 5 }))

    await within(dialog).findByRole('option', { name: 'Асель' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Сотрудник'), 'e1')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Добавить' }))
    await waitFor(() =>
      expect(sentBody(fetchMock, `POST /venues/c/shifts/${D}/items`)).toEqual({ employee_id: 'e1', exit_time: '01:00' }),
    )
  })

  it('marks a driver as not working with a reason', async () => {
    vi.spyOn(window, 'prompt').mockReturnValue('заболел')
    const fetchMock = routeFetch({
      [`GET /shifts/${D}`]: summary,
      [`GET /shifts/${D}/drivers`]: [{ driver_id: 'd1', full_name: 'Ержан', phone: '+77010000003', complete: true, absent: false, reason: null, target: null }],
      [`PUT /shifts/${D}/absences/d1`]: new Response(null, { status: 204 }),
    })
    renderWithQuery(<ShiftPage />)

    await userEvent.click(screen.getByRole('tab', { name: 'Водители' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Не работает' }))

    await waitFor(() => expect(sentBody(fetchMock, `PUT /shifts/${D}/absences/d1`)).toEqual({ reason: 'заболел' }))
  })

  it('late answers notifier shows a toast and counts', async () => {
    routeFetch({
      [`GET /shifts/${D}/late`]: [{ venue_id: 'b', venue_name: 'Мега', needed: true, expected_people: 6, answered_at: '2026-11-28T13:30:00Z' }],
    })
    const onCount = vi.fn()
    renderWithQuery(<LateAnswersNotifier onCount={onCount} />)

    expect(await screen.findByText('Мега ответил(о) поздно: ~6 чел.')).toBeInTheDocument()
    expect(onCount).toHaveBeenLastCalledWith(1)
  })
})
