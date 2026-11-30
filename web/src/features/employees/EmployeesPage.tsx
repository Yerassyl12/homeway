import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { Pager } from '../../components/Pager'
import { prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import { allVenues } from '../venues/api'
import {
  listEmployees,
  PAGE_SIZE,
  setEmployeeActive,
  type Employee,
  type EmployeeFilters,
} from './api'
import { EmployeeDialog } from './EmployeeDialog'
import { ImportDialog } from './ImportDialog'

export function EmployeesPage() {
  const queryClient = useQueryClient()
  const [filters, setFilters] = useState<EmployeeFilters>({
    venueId: '',
    q: '',
    active: 'true',
    offset: 0,
  })
  const [editing, setEditing] = useState<Employee | 'new' | null>(null)
  const [importing, setImporting] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  const venues = useQuery({ queryKey: ['all-venues'], queryFn: allVenues })
  const query = useQuery({
    queryKey: ['employees', filters],
    queryFn: () => listEmployees(filters),
    placeholderData: keepPreviousData,
  })
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['employees'] })

  const toggle = useMutation({
    mutationFn: (e: Employee) => setEmployeeActive(e.id, !e.is_active),
    onSuccess: () => void invalidate(),
    onError: (e) => setActionError(e instanceof ApiError ? e.message : t.common.error),
  })

  const update = (patch: Partial<EmployeeFilters>) =>
    setFilters((f) => ({ ...f, offset: 0, ...patch }))

  const data = query.data
  return (
    <section>
      <header className="page-header">
        <h1>{t.employees.title}</h1>
        <div className="actions">
          <button type="button" className="btn" onClick={() => setImporting(true)}>
            {t.employees.import}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}>
            {t.employees.create}
          </button>
        </div>
      </header>

      <div className="filters">
        <input
          type="search"
          placeholder={t.employees.search}
          aria-label={t.employees.search}
          value={filters.q}
          onChange={(e) => update({ q: e.target.value })}
        />
        <select
          aria-label={t.employees.venue}
          value={filters.venueId}
          onChange={(e) => update({ venueId: e.target.value })}
        >
          <option value="">{t.employees.allVenues}</option>
          {(venues.data ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>
        <select
          aria-label={t.users.status}
          value={filters.active}
          onChange={(e) => update({ active: e.target.value as 'true' | 'false' })}
        >
          <option value="true">{t.employees.activeOnly}</option>
          <option value="false">{t.employees.removedOnly}</option>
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
                <th>{t.employees.venue}</th>
                <th>{t.employees.position}</th>
                <th>{t.employees.homeNote}</th>
                <th>{t.users.actions}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={6} className="muted center">
                    {t.employees.empty}
                  </td>
                </tr>
              )}
              {data.items.map((e) => (
                <tr key={e.id} className={e.is_active ? '' : 'row-inactive'}>
                  <td>{e.full_name}</td>
                  <td className="nowrap">{prettyPhone(e.phone)}</td>
                  <td>{e.venue_name}</td>
                  <td>{e.position ?? '—'}</td>
                  <td className="muted">{e.home_note ?? ''}</td>
                  <td className="actions">
                    <button type="button" className="btn btn-small" onClick={() => setEditing(e)}>
                      {t.common.edit}
                    </button>
                    <button
                      type="button"
                      className={`btn btn-small ${e.is_active ? 'btn-danger' : ''}`}
                      onClick={() =>
                        (!e.is_active || window.confirm(t.employees.confirmRemove(e.full_name))) &&
                        toggle.mutate(e)
                      }
                    >
                      {e.is_active ? t.employees.remove : t.employees.restore}
                    </button>
                  </td>
                </tr>
              ))}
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

      {importing && (
        <ImportDialog onClose={() => setImporting(false)} onAdded={() => void invalidate()} />
      )}
      {editing && (
        <EmployeeDialog
          employee={editing === 'new' ? null : editing}
          defaultVenueId={filters.venueId}
          onCancel={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void invalidate()
          }}
        />
      )}
    </section>
  )
}
