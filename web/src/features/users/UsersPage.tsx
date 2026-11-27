import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, type UserOut } from '../../api/client'
import { prettyPhone } from '../../lib/phone'
import { formatAlmaty } from '../../lib/time'
import { t } from '../../strings'
import { useAuth } from '../auth/useAuth'
import { listUsers, PAGE_SIZE, resetPassword, setActive, type UserFilters } from './api'
import { CreateUserDialog } from './CreateUserDialog'
import { TempPasswordDialog } from './TempPasswordDialog'

export function UsersPage() {
  const { user: me } = useAuth()
  const queryClient = useQueryClient()
  const [filters, setFilters] = useState<UserFilters>({ q: '', role: '', active: '', offset: 0 })
  const [creating, setCreating] = useState(false)
  const [shownPassword, setShownPassword] = useState<{ name: string; password: string } | null>(
    null,
  )
  const [actionError, setActionError] = useState<string | null>(null)

  const query = useQuery({
    queryKey: ['users', filters],
    queryFn: () => listUsers(filters),
    placeholderData: keepPreviousData,
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['users'] })
  const onError = (e: unknown) => setActionError(e instanceof ApiError ? e.message : t.common.error)

  const reset = useMutation({
    mutationFn: (u: UserOut) => resetPassword(u.id).then((r) => ({ u, r })),
    onSuccess: ({ u, r }) => {
      setShownPassword({ name: u.full_name, password: r.temp_password })
      void invalidate()
    },
    onError,
  })
  const toggle = useMutation({
    mutationFn: (u: UserOut) => setActive(u.id, !u.is_active),
    onSuccess: () => void invalidate(),
    onError,
  })

  const update = (patch: Partial<UserFilters>) =>
    setFilters((f) => ({ ...f, offset: 0, ...patch }))

  const data = query.data
  return (
    <section>
      <header className="page-header">
        <h1>{t.users.title}</h1>
        <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
          {t.users.create}
        </button>
      </header>

      <div className="filters">
        <input
          type="search"
          placeholder={t.users.search}
          value={filters.q}
          onChange={(e) => update({ q: e.target.value })}
          aria-label={t.users.search}
        />
        <select
          value={filters.role}
          onChange={(e) => update({ role: e.target.value as UserFilters['role'] })}
          aria-label={t.users.role}
        >
          <option value="">{t.users.allRoles}</option>
          <option value="driver">{t.roles.driver}</option>
          <option value="venue_admin">{t.roles.venue_admin}</option>
          <option value="company_admin">{t.roles.company_admin}</option>
        </select>
        <select
          value={filters.active}
          onChange={(e) => update({ active: e.target.value as UserFilters['active'] })}
          aria-label={t.users.status}
        >
          <option value="">{t.users.allStatuses}</option>
          <option value="true">{t.users.activeOnly}</option>
          <option value="false">{t.users.inactiveOnly}</option>
        </select>
      </div>

      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}
      {query.isError && <p className="error">{t.common.error}</p>}
      {query.isPending && <p className="muted">{t.common.loading}</p>}

      {data && (
        <>
          <table className="table">
            <thead>
              <tr>
                <th>{t.users.name}</th>
                <th>{t.users.phone}</th>
                <th>{t.users.role}</th>
                <th>{t.users.status}</th>
                <th>{t.users.lastLogin}</th>
                <th>{t.users.actions}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={6} className="muted center">
                    {t.users.empty}
                  </td>
                </tr>
              )}
              {data.items.map((u) => {
                const isMe = u.id === me?.id
                return (
                  <tr key={u.id} className={u.is_active ? '' : 'row-inactive'}>
                    <td>{u.full_name}</td>
                    <td className="nowrap">{prettyPhone(u.phone)}</td>
                    <td>{t.roles[u.role]}</td>
                    <td>
                      <span className={`badge ${u.is_active ? 'badge-ok' : 'badge-off'}`}>
                        {u.is_active ? t.users.active : t.users.inactive}
                      </span>
                      {u.must_change_password && u.is_active && (
                        <span className="badge badge-warn">{t.users.pendingPassword}</span>
                      )}
                    </td>
                    <td className="nowrap muted">
                      {u.last_login_at ? formatAlmaty(u.last_login_at) : t.users.never}
                    </td>
                    <td className="actions">
                      {isMe ? (
                        <span className="muted">{t.users.you}</span>
                      ) : (
                        <>
                          <button
                            type="button"
                            className="btn btn-small"
                            onClick={() =>
                              window.confirm(t.users.confirmReset(u.full_name)) && reset.mutate(u)
                            }
                          >
                            {t.users.resetPassword}
                          </button>
                          <button
                            type="button"
                            className={`btn btn-small ${u.is_active ? 'btn-danger' : ''}`}
                            onClick={() =>
                              (!u.is_active ||
                                window.confirm(t.users.confirmDeactivate(u.full_name))) &&
                              toggle.mutate(u)
                            }
                          >
                            {u.is_active ? t.users.deactivate : t.users.activate}
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <footer className="pager">
            <span className="muted">{t.users.total(data.total)}</span>
            <button
              type="button"
              className="btn btn-small"
              disabled={filters.offset === 0}
              onClick={() => setFilters((f) => ({ ...f, offset: f.offset - PAGE_SIZE }))}
            >
              {t.users.prev}
            </button>
            <button
              type="button"
              className="btn btn-small"
              disabled={filters.offset + PAGE_SIZE >= data.total}
              onClick={() => setFilters((f) => ({ ...f, offset: f.offset + PAGE_SIZE }))}
            >
              {t.users.next}
            </button>
          </footer>
        </>
      )}

      {creating && (
        <CreateUserDialog
          onCancel={() => setCreating(false)}
          onCreated={(name, password) => {
            setCreating(false)
            setShownPassword({ name, password })
            void invalidate()
          }}
        />
      )}
      {shownPassword && (
        <TempPasswordDialog
          name={shownPassword.name}
          password={shownPassword.password}
          onClose={() => setShownPassword(null)}
        />
      )}
    </section>
  )
}
