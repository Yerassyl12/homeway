import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import { AuthProvider } from './features/auth/AuthProvider'
import { TempPasswordDialog } from './features/users/TempPasswordDialog'

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function user(role: string, mustChange = false) {
  return {
    id: 'u1',
    phone: '+77010000000',
    full_name: 'Тест Пользователь',
    role,
    is_active: true,
    must_change_password: mustChange,
    created_at: '2026-11-27T10:00:00Z',
    last_login_at: null,
  }
}

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('App', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('shows login when there is no session cookie', async () => {
    fetchMock.mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: '' } }))

    renderApp()

    expect(await screen.findByRole('heading', { name: 'Вход' })).toBeInTheDocument()
  })

  it('logs in and shows wrong-platform message for a driver', async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, { error: { code: 'unauthorized', message: '' } }))
      .mockResolvedValueOnce(
        json(200, { access_token: 'a', expires_in: 900, must_change_password: false, user: user('driver') }),
      )
    renderApp()

    await userEvent.type(await screen.findByLabelText('Номер телефона'), '87010000000')
    await userEvent.type(screen.getByLabelText('Пароль'), 'secret-pass')
    await userEvent.click(screen.getByRole('button', { name: 'Войти' }))

    expect(
      await screen.findByText('Этот аккаунт работает в мобильном приложении'),
    ).toBeInTheDocument()
    const body = JSON.parse(fetchMock.mock.calls[1][1].body as string)
    expect(body).toMatchObject({ phone: '+7 (701) 000-00-00', client: 'web' })
  })

  it('forces password change for a temporary password', async () => {
    fetchMock.mockResolvedValueOnce(
      json(200, { access_token: 'a', expires_in: 900, must_change_password: true, user: user('company_admin', true) }),
    )

    renderApp()

    expect(await screen.findByRole('heading', { name: 'Смена пароля' })).toBeInTheDocument()
  })

  it('restores an admin session from cookie and opens the shift page with all sections', async () => {
    fetchMock.mockImplementation((url: string) =>
      Promise.resolve(
        url.includes('/auth/refresh')
          ? json(200, { access_token: 'a', expires_in: 900, must_change_password: false, user: user('company_admin') })
          : url.includes('/late')
            ? json(200, [])
            : url.includes('/shifts/')
              ? json(200, { shift_date: '2026-11-28', answer_deadline: '', list_deadline: '', venues: [] })
              : json(200, { items: [], total: 0 }),
      ),
    )

    renderApp()

    expect(await screen.findByRole('heading', { name: 'Смена' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation')
    for (const section of ['Смена', 'Заведения', 'Сотрудники', 'Водители', 'Карта дорог', 'Пользователи', 'Журнал событий']) {
      expect(within(nav).getByRole('link', { name: section })).toBeInTheDocument()
    }
    await waitFor(() => expect(screen.getByText('Заведений нет')).toBeInTheDocument())
  })
})

describe('TempPasswordDialog', () => {
  it('shows the password and closes', async () => {
    const onClose = vi.fn()
    render(<TempPasswordDialog name="Ерлан" password="Abc234defG" onClose={onClose} />)

    expect(screen.getByTestId('temp-password')).toHaveTextContent('Abc234defG')
    await userEvent.click(screen.getByRole('button', { name: 'Я передал пароль, закрыть' }))
    expect(onClose).toHaveBeenCalledOnce()
  })
})
