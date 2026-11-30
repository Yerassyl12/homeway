import { useState } from 'react'
import { Link } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { Pager } from '../../components/Pager'
import { t } from '../../strings'
import { listVenues, PAGE_SIZE, setVenueActive, type Venue } from './api'
import { VenueDialog } from './VenueDialog'

export function VenuesPage() {
  const queryClient = useQueryClient()
  const [filters, setFilters] = useState({ q: '', active: 'true' as '' | 'true' | 'false', offset: 0 })
  const [editing, setEditing] = useState<Venue | 'new' | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const query = useQuery({
    queryKey: ['venues', filters],
    queryFn: () => listVenues(filters),
    placeholderData: keepPreviousData,
  })
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['venues'] })

  const toggle = useMutation({
    mutationFn: (v: Venue) => setVenueActive(v.id, !v.is_active),
    onSuccess: () => void invalidate(),
    onError: (e) => setActionError(e instanceof ApiError ? e.message : t.common.error),
  })

  const data = query.data
  return (
    <section>
      <header className="page-header">
        <h1>{t.venues.title}</h1>
        <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}>
          {t.venues.create}
        </button>
      </header>

      <div className="filters">
        <input
          type="search"
          placeholder={t.venues.search}
          aria-label={t.venues.search}
          value={filters.q}
          onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value, offset: 0 }))}
        />
        <select
          aria-label={t.users.status}
          value={filters.active}
          onChange={(e) =>
            setFilters((f) => ({ ...f, active: e.target.value as '' | 'true' | 'false', offset: 0 }))
          }
        >
          <option value="true">{t.venues.activeOnly}</option>
          <option value="false">{t.venues.inactiveOnly}</option>
          <option value="">{t.users.allStatuses}</option>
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
                <th>{t.venues.name}</th>
                <th>{t.venues.kind}</th>
                <th>{t.venues.address}</th>
                <th>{t.venues.admins}</th>
                <th>{t.venues.employees}</th>
                <th>{t.users.actions}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={6} className="muted center">
                    {t.venues.empty}
                  </td>
                </tr>
              )}
              {data.items.map((v) => (
                <tr key={v.id} className={v.is_active ? '' : 'row-inactive'}>
                  <td>
                    <strong>{v.name}</strong>
                    {v.pickup_note && <div className="muted small">{v.pickup_note}</div>}
                  </td>
                  <td>{t.venueKinds[v.kind]}</td>
                  <td>{v.address_text}</td>
                  <td>
                    {v.admins.length === 0 ? (
                      <span className="badge badge-warn">{t.venues.noAdminsBadge}</span>
                    ) : (
                      v.admins.map((a) => a.full_name).join(', ')
                    )}
                  </td>
                  <td>{v.employees_count}</td>
                  <td className="actions">
                    {v.is_active && (
                      <Link className="btn btn-small" to={`/employees?venue=${v.id}`}>
                        {t.employees.title}
                      </Link>
                    )}
                    <button type="button" className="btn btn-small" onClick={() => setEditing(v)}>
                      {t.common.edit}
                    </button>
                    <button
                      type="button"
                      className={`btn btn-small ${v.is_active ? 'btn-danger' : ''}`}
                      onClick={() =>
                        (!v.is_active || window.confirm(t.venues.confirmDeactivate(v.name))) &&
                        toggle.mutate(v)
                      }
                    >
                      {v.is_active ? t.venues.deactivate : t.venues.activate}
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

      {editing && (
        <VenueDialog
          venue={editing === 'new' ? null : editing}
          onCancel={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void invalidate()
            void queryClient.invalidateQueries({ queryKey: ['all-venues'] })
          }}
        />
      )}
    </section>
  )
}
