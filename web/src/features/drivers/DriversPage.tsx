import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { Pager } from '../../components/Pager'
import { prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import { listDrivers, PAGE_SIZE, type Driver } from './api'
import { DriverCard } from './DriverCard'
import { setActive } from '../users/api'
import { CreateUserDialog } from '../users/CreateUserDialog'
import { TempPasswordDialog } from '../users/TempPasswordDialog'

type Complete = '' | 'true' | 'false'

/** Что мешает водителю участвовать в расчёте. */
function missing(d: Driver): string[] {
  const out: string[] = []
  if (!d.home) out.push(t.drivers.missingHome)
  if (!d.vehicle) out.push(t.drivers.missingVehicle)
  return out
}

export function DriversPage() {
  const queryClient = useQueryClient()
  const [filters, setFilters] = useState({ q: '', complete: '' as Complete, offset: 0 })
  const [open, setOpen] = useState<Driver | null>(null)
  const [removeError, setRemoveError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  // Новый водитель: сначала показать временный пароль, затем открыть карточку (дом, машина).
  const [created, setCreated] = useState<{ driver: Driver; password: string } | null>(null)
  // «Удалить» = отключить: водитель пропадает из списка и не может войти,
  // а его рейсы остаются в архиве и Excel. Вернуть — в «Пользователи» → «Включить».
  const remove = useMutation({
    mutationFn: (d: Driver) => setActive(d.id, false),
    onMutate: () => setRemoveError(null),
    onError: (e) => setRemoveError(e instanceof ApiError ? e.message : t.common.error),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: ['drivers'] }),
  })

  const query = useQuery({
    queryKey: ['drivers', filters],
    queryFn: () => listDrivers(filters),
    placeholderData: keepPreviousData,
  })

  const data = query.data
  return (
    <section>
      <header className="page-header">
        <h1>{t.drivers.title}</h1>
        <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
          {t.drivers.create}
        </button>
      </header>

      <div className="filters">
        <input
          type="search"
          placeholder={t.drivers.search}
          aria-label={t.drivers.search}
          value={filters.q}
          onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value, offset: 0 }))}
        />
        <select
          aria-label={t.drivers.readiness}
          value={filters.complete}
          onChange={(e) =>
            setFilters((f) => ({ ...f, complete: e.target.value as Complete, offset: 0 }))
          }
        >
          <option value="">{t.drivers.all}</option>
          <option value="false">{t.drivers.incompleteOnly}</option>
          <option value="true">{t.drivers.completeOnly}</option>
        </select>
      </div>

      {query.isError && <p className="error">{t.common.error}</p>}
      {removeError && (
        <p className="error" role="alert">
          {removeError}
        </p>
      )}
      {query.isPending && <p className="muted">{t.common.loading}</p>}

      {data && (
        <>
          <table className="table">
            <thead>
              <tr>
                <th>{t.users.name}</th>
                <th>{t.users.phone}</th>
                <th>{t.drivers.vehicle}</th>
                <th>{t.drivers.seats}</th>
                <th>{t.drivers.preferred}</th>
                <th>{t.drivers.readiness}</th>
                <th>{t.users.actions}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={7} className="muted center">
                    {t.drivers.empty}
                  </td>
                </tr>
              )}
              {data.items.map((d) => {
                const gaps = missing(d)
                return (
                  <tr key={d.id}>
                    <td>{d.full_name}</td>
                    <td className="nowrap">{prettyPhone(d.phone)}</td>
                    <td>
                      {d.vehicle ? (
                        <>
                          <span className="plate">{d.vehicle.plate_display}</span>
                          <div className="muted small">
                            {d.vehicle.make_model}, {d.vehicle.color}
                          </div>
                        </>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                    <td>{d.vehicle?.seats ?? '—'}</td>
                    <td>{d.preferred_venues.map((v) => v.name).join(', ') || '—'}</td>
                    <td>
                      {gaps.length === 0 ? (
                        <span className="badge badge-ok">{t.drivers.ready}</span>
                      ) : (
                        <span className="badge badge-warn">{gaps.join(', ')}</span>
                      )}
                    </td>
                    <td className="actions">
                      <button type="button" className="btn btn-small" onClick={() => setOpen(d)}>
                        {t.common.edit}
                      </button>{' '}
                      <button
                        type="button"
                        className="btn btn-small btn-danger"
                        disabled={remove.isPending}
                        onClick={() => window.confirm(t.drivers.confirmRemove(d.full_name)) && remove.mutate(d)}
                      >
                        {t.drivers.remove}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <Pager
            total={data.total}
            offset={filters.offset}
            pageSize={PAGE_SIZE}
            onOffset={(offset) => setFilters((f) => ({ ...f, offset }))}
          />
        </>
      )}

      {creating && (
        <CreateUserDialog
          fixedRole="driver"
          title={t.drivers.createTitle}
          onCancel={() => setCreating(false)}
          onCreated={(name, password, id, phone) => {
            setCreating(false)
            void queryClient.invalidateQueries({ queryKey: ['drivers'] })
            setCreated({
              password,
              driver: {
                id,
                full_name: name,
                phone,
                is_active: true,
                home: null,
                home_note: null,
                location_source: null,
                source_link: null,
                notes: null,
                preferred_venues: [],
                vehicle: null,
                complete: false,
              },
            })
          }}
        />
      )}
      {created && (
        <TempPasswordDialog
          name={created.driver.full_name}
          password={created.password}
          onClose={() => {
            setOpen(created.driver) // сразу заполнить дом и машину
            setCreated(null)
          }}
        />
      )}
      {open && (
        <DriverCard
          driver={open}
          onClose={() => setOpen(null)}
          onChanged={() => void queryClient.invalidateQueries({ queryKey: ['drivers'] })}
        />
      )}
    </section>
  )
}
