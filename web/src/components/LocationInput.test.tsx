import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { LocationValue, Point } from '../api/geo'
import { LocationInput } from './LocationInput'

// Карта в jsdom не рисуется (нет WebGL): подменяем её кнопкой «клик по карте».
vi.mock('./MapPicker', () => ({
  MapPicker: ({ point, onChange }: { point: Point | null; onChange?: (p: Point) => void }) => (
    <div>
      <span data-testid="marker">{point ? `${point.lat},${point.lon}` : 'нет точки'}</span>
      <button type="button" onClick={() => onChange?.({ lat: 43.25, lon: 76.9 })}>
        клик по карте
      </button>
    </div>
  ),
}))

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function Harness({ onValue }: { onValue: (v: LocationValue) => void }) {
  const [value, setValue] = useState<LocationValue | null>(null)
  return (
    <LocationInput
      label="Дом"
      value={value}
      onChange={(v) => {
        setValue(v)
        onValue(v)
      }}
    />
  )
}

describe('LocationInput', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('a written address: pick one of the variants; a street only asks to move the point', async () => {
    fetchMock.mockResolvedValueOnce(
      json(200, [
        { label: 'улица Панфилова, 26', lat: 43.2601, lon: 76.945, exact: true },
        { label: 'Панфилов көшесі, 26', lat: 43.31, lon: 76.99, exact: true },
      ]),
    )
    const onValue = vi.fn()
    render(<Harness onValue={onValue} />)
    await userEvent.type(screen.getByRole('textbox'), 'Панфилова 26{Enter}')
    expect(String(fetchMock.mock.calls[0][0])).toContain('/geo/search?q=%D0%9F')
    await userEvent.click(await screen.findByRole('button', { name: 'улица Панфилова, 26' }))
    expect(onValue).toHaveBeenLastCalledWith({ point: { lat: 43.2601, lon: 76.945 }, source: 'address', link: null })
    expect(screen.queryByRole('button', { name: 'Панфилов көшесі, 26' })).not.toBeInTheDocument()

    fetchMock.mockResolvedValueOnce(json(200, [{ label: 'улица Панфилова', lat: 43.255, lon: 76.944, exact: false }]))
    await userEvent.clear(screen.getByRole('textbox'))
    await userEvent.type(screen.getByRole('textbox'), 'Панфилова 999{Enter}')
    expect(await screen.findByText(/Дом с таким номером не нашли/)).toBeInTheDocument()

    fetchMock.mockResolvedValueOnce(json(200, []))
    await userEvent.clear(screen.getByRole('textbox'))
    await userEvent.type(screen.getByRole('textbox'), 'Несуществующая 1{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('Такой адрес не нашли')
  })

  it('puts the point from a pasted 2GIS link on the map', async () => {
    fetchMock.mockResolvedValueOnce(
      json(200, {
        lat: 43.262281,
        lon: 76.922389,
        source: '2gis_link',
        link: 'https://2gis.kz/almaty/geo/1/76.922389,43.262281',
        approximate: false,
      }),
    )
    const onValue = vi.fn()
    render(<Harness onValue={onValue} />)

    await userEvent.click(screen.getByRole('textbox'))
    await userEvent.paste('https://go.2gis.com/6Vpix')

    await waitFor(() => expect(screen.getByTestId('marker')).toHaveTextContent('43.262281,76.922389'))
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ text: 'https://go.2gis.com/6Vpix' })
    expect(onValue).toHaveBeenLastCalledWith({
      point: { lat: 43.262281, lon: 76.922389 },
      source: '2gis_link',
      link: 'https://2gis.kz/almaty/geo/1/76.922389,43.262281',
    })
    expect(screen.getByText(/Точка из ссылки 2GIS/)).toBeInTheDocument()
  })

  it('shows the server error and keeps the map usable', async () => {
    fetchMock.mockResolvedValueOnce(
      json(422, { error: { code: 'location_not_found', message: 'Поставьте точку на карте вручную' } }),
    )
    render(<Harness onValue={vi.fn()} />)

    await userEvent.type(screen.getByRole('textbox'), 'Абая 10{Enter}')

    expect(await screen.findByRole('alert')).toHaveTextContent('вручную')
    expect(screen.getByTestId('marker')).toHaveTextContent('нет точки')
  })

  it('warns when the link had only the map center', async () => {
    fetchMock.mockResolvedValueOnce(
      json(200, { lat: 43.25, lon: 76.93, source: '2gis_link', link: 'x', approximate: true }),
    )
    render(<Harness onValue={vi.fn()} />)

    await userEvent.type(screen.getByRole('textbox'), 'https://2gis.kz/almaty?m=76.93,43.25')
    await userEvent.click(screen.getByRole('button', { name: 'Найти' }))

    expect(await screen.findByText(/точка примерная/)).toBeInTheDocument()
  })

  it('a click on the map makes it a manual pin', async () => {
    const onValue = vi.fn()
    render(<Harness onValue={onValue} />)

    await userEvent.click(screen.getByRole('button', { name: 'клик по карте' }))

    expect(onValue).toHaveBeenCalledWith({ point: { lat: 43.25, lon: 76.9 }, source: 'map_pin', link: null })
    expect(screen.getByText(/вручную на карте/)).toBeInTheDocument()
  })
})
