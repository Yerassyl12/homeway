import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { json, renderWithQuery, routeFetch, sentBody } from '../../test/helpers'
import type { Draft } from './draftApi'
import { PlanTab } from './PlanTab'
import { shiftMoment } from './time'

const D = '2026-12-01'
const at = (clock: string) => shiftMoment(D, clock)
const stop = (id: string, name: string) => ({ item_id: id, full_name: name, exit_at: at('23:00'), eta: at('23:30') })
const trip = (id: string, driver_id: string | null, state: 'planned' | 'started' | 'finished' = 'planned') => ({
  id, label: `Алма#${id}`, venue_id: 'v1', venue_name: 'Алма', driver_id, state, edited: false,
  arrive_at: at('22:55'), ready_at: at('23:00'), end_at: at('23:30'), distance_m: 8450,
  stops: [stop(`${id}a`, `Асель ${id}`), stop(`${id}b`, `Болат ${id}`)],
})
const draft: Draft = {
  id: 'dr', revision: 4, base_version: 1, base_published: true, updated_by: 'Админ', updated_at: at('21:00'), undo: null,
  trips: [trip('1', 'd1'), trip('2', 'd2'), trip('3', 'd1', 'finished'), trip('4', null)],
  drivers: [
    { driver_id: 'd1', full_name: 'Ержан', seats: 4, working: true, trips_count: 2 },
    { driver_id: 'd2', full_name: 'Самат', seats: 4, working: true, trips_count: 1 },
  ],
  venues: [{ venue_id: 'v1', name: 'Алма' }],
  loose: [{ item_id: 'x', full_name: 'Одинокий', exit_at: at('01:00'), venue_id: 'v1' }],
  changes: [], warnings: [],
}
const edited: Draft = {
  ...draft, revision: 5, undo: 'Рейс Алма#1: Ержан → Самат', changes: ['Рейс Алма#1: Ержан → Самат'],
  warnings: [
    { text: 'Самат опоздает на 15 мин', trip_ids: ['1'], new: true },
    { text: 'Старое', trip_ids: [], new: false },
  ],
}
const plan = {
  id: 'p1', kind: 'final', status: 'published', version: 1, built_at: '', published_at: at('21:30'), outdated: false,
  can_rebuild: true, edits: 0, warnings: [], drivers: [], uncovered: [],
}
const conflict = (code: string, message: string) => () => json(409, { error: { code, message } })

async function start(d: Draft, routes: Record<string, unknown> = {}) {
  const mock = routeFetch({
    [`GET /shifts/${D}/plan`]: plan, [`POST /shifts/${D}/draft`]: d, [`GET /shifts/${D}/draft`]: d, ...routes,
  })
  renderWithQuery(<PlanTab date={D} />)
  await userEvent.click(await screen.findByRole('button', { name: 'Править' }))
  await screen.findByText(/Правка плана/)
  return mock
}
const row = (n: string) => screen.getByRole('listitem', { name: `Алма#${n}` })
const CHANGES = 'POST /drafts/dr/changes'

describe('PlanEditor', () => {
  beforeEach(() => vi.spyOn(window, 'confirm').mockReturnValue(true))
  afterEach(() => vi.unstubAllGlobals())

  it('gives a trip in three clicks and shows reasons', async () => {
    const mock = await start(draft, {
      'GET /drafts/dr/trips/1/drivers': [
        { driver_id: 'd2', full_name: 'Самат', trips_count: 1, drive_s: 130, reasons: ['Самат опоздает на 15 мин'], possible: true },
        { driver_id: 'd9', full_name: 'Болеющий', trips_count: 0, drive_s: null, reasons: ['Не работает: грипп'], possible: false },
      ],
      [CHANGES]: edited,
    })
    await userEvent.click(within(row('1')).getByRole('button', { name: 'Отдать другому' }))
    expect(await screen.findByText(/ехать 3 мин/)).toBeInTheDocument()
    expect(screen.getByText('Не работает: грипп')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Болеющий/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Всё равно отдать: Самат' }))
    await waitFor(() =>
      expect(sentBody(mock, CHANGES)).toEqual({ revision: 4, kind: 'assign', trip_id: '1', driver_id: 'd2' }),
    )
    expect(await screen.findByText('Правка плана, изменено: 1')).toBeInTheDocument()
    expect(within(row('1')).getByText('Самат опоздает на 15 мин')).toBeInTheDocument()
  })

  it.each([
    ['take off', 'Снять с водителя', { kind: 'assign', trip_id: '1', driver_id: null }],
    ['swap', 'Поменять', { kind: 'swap', trip_id: '1', other_id: '2' }],
  ])('%s', async (_, button, body) => {
    const mock = await start(draft, { 'GET /drafts/dr/trips/1/drivers': [], [CHANGES]: edited })
    await userEvent.click(within(row('1')).getByRole('button', { name: 'Отдать другому' }))
    await userEvent.selectOptions(screen.getByLabelText('Поменять с рейсом'), '2')
    await userEvent.click(screen.getByRole('button', { name: button }))
    await waitFor(() => expect(sentBody(mock, CHANGES)).toEqual({ revision: 4, ...body }))
  })

  it('changes the drop-off order', async () => {
    const mock = await start(draft, { [CHANGES]: edited })
    await userEvent.click(within(row('1')).getByRole('button', { name: 'Высадить раньше: Болат 1' }))
    expect(sentBody(mock, CHANGES)).toEqual({ revision: 4, kind: 'order', trip_id: '1', item_ids: ['1b', '1a'] })
  })

  it('moves a person, seats a loose one', async () => {
    const mock = await start(draft, { [CHANGES]: edited })
    await userEvent.click(screen.getByRole('button', { name: 'Посадить: Одинокий' }))
    expect(screen.queryByRole('button', { name: 'Сюда: Алма#3' })).not.toBeInTheDocument() // закончился
    expect(screen.queryByRole('button', { name: /Убрать из рейса/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Сюда: Алма#2' }))
    expect(sentBody(mock, CHANGES)).toEqual({ revision: 4, kind: 'move', item_id: 'x', other_id: '2' })
  })

  it('adds a trip after midnight on the next calendar day', async () => {
    const mock = await start(draft, { [CHANGES]: edited })
    await userEvent.click(screen.getByRole('button', { name: 'Добавить рейс' }))
    const dialog = screen.getByRole('dialog')
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /Одинокий/ }))
    await userEvent.selectOptions(within(dialog).getByLabelText('Водитель'), 'd2')
    await userEvent.type(within(dialog).getByLabelText(/Водитель на точке/), '00:50')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Добавить' }))
    expect(sentBody(mock, CHANGES)).toEqual({
      revision: 4, kind: 'add', venue_id: 'v1', item_ids: ['x'], driver_id: 'd2', arrive_at: '2026-12-01T19:50:00.000Z',
    })
  })

  it('deletes a trip; a finished one has no buttons', async () => {
    const mock = await start(draft, { [CHANGES]: edited })
    expect(within(row('3')).queryByRole('button')).not.toBeInTheDocument()
    await userEvent.click(within(row('2')).getByRole('button', { name: 'Удалить' }))
    expect(sentBody(mock, CHANGES)).toEqual({ revision: 4, kind: 'delete', trip_id: '2' })
  })

  it('publishes only after the new warnings are confirmed', async () => {
    const mock = await start(edited, { 'POST /drafts/dr/publish': plan })
    await userEvent.click(screen.getByRole('button', { name: 'Опубликовать' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText('Рейс Алма#1: Ержан → Самат')).toBeInTheDocument()
    expect(within(dialog).queryByText('Старое')).not.toBeInTheDocument()
    const publish = within(dialog).getByRole('button', { name: 'Опубликовать' })
    expect(publish).toBeDisabled()
    await userEvent.click(within(dialog).getByRole('checkbox'))
    await userEvent.click(publish)
    expect(sentBody(mock, 'POST /drafts/dr/publish')).toEqual({ revision: 5, confirmed: ['Самат опоздает на 15 мин'] })
    expect(await screen.findByRole('button', { name: 'Править' })).toBeInTheDocument()
  })

  it('another admin changed the plan: shows theirs, keeps nothing stale', async () => {
    await start(draft, {
      [CHANGES]: conflict('draft_changed', 'План изменил другой админ'),
      [`GET /shifts/${D}/draft`]: edited,
    })
    await userEvent.click(within(row('2')).getByRole('button', { name: 'Удалить' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('План изменил другой админ')
    expect(await screen.findByText('Правка плана, изменено: 1')).toBeInTheDocument()
  })

  it('refused change explains why and keeps the dialog open', async () => {
    await start(draft, { [CHANGES]: conflict('car_full', 'В машину не поместятся 5 чел.') })
    await userEvent.click(screen.getByRole('button', { name: 'Посадить: Одинокий' }))
    await userEvent.click(screen.getByRole('button', { name: 'Сюда: Алма#2' }))
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('не поместятся')
  })

  it('undo', async () => {
    const mock = await start(edited, { 'POST /drafts/dr/undo': draft })
    await userEvent.click(screen.getByRole('button', { name: 'Отменить последнее' }))
    expect(sentBody(mock, 'POST /drafts/dr/undo')).toEqual({ revision: 5 })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Отменить последнее' })).toBeDisabled())
  })

  it('no rebuild once trips are running; unpublished edits are visible', async () => {
    routeFetch({ [`GET /shifts/${D}/plan`]: { ...plan, can_rebuild: false, edits: 2 } })
    renderWithQuery(<PlanTab date={D} />)
    expect(await screen.findByRole('button', { name: 'Продолжить правку (2)' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Построить заново' })).not.toBeInTheDocument()
    expect(screen.getByText(/неопубликованные правки: 2/)).toBeInTheDocument()
  })
})
