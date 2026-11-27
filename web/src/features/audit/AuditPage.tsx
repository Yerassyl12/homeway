import { useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { api, type UserOut } from '../../api/client'
import { almatyDayStartUtc, almatyNextDayStartUtc, formatAlmaty } from '../../lib/time'
import { t } from '../../strings'
import { ACTION_LABELS, actionLabel, describePayload } from './actionLabels'

interface AuditEvent {
  id: number
  occurred_at: string
  actor_user_id: string | null
  actor_role: string | null
  actor_name: string | null
  action: string
  entity_type: string | null
  entity_id: string | null
  payload: Record<string, unknown>
  ip: string | null
}

interface Filters {
  actor: string
  action: string
  from: string
  to: string
}

function buildParams(filters: Filters, beforeId?: number): URLSearchParams {
  const params = new URLSearchParams({ limit: '50' })
  if (filters.actor) params.set('actor', filters.actor)
  if (filters.action) params.set('action', filters.action)
  if (filters.from) params.set('from', almatyDayStartUtc(filters.from))
  if (filters.to) params.set('to', almatyNextDayStartUtc(filters.to))
  if (beforeId) params.set('before_id', String(beforeId))
  return params
}

export function AuditPage() {
  const [filters, setFilters] = useState<Filters>({ actor: '', action: '', from: '', to: '' })

  const users = useQuery({
    queryKey: ['users', 'all-for-filter'],
    queryFn: () => api<{ items: UserOut[] }>('/users?limit=200'),
  })
  const usersById = new Map(users.data?.items.map((u) => [u.id, u.full_name]))

  const events = useInfiniteQuery({
    queryKey: ['audit', filters],
    queryFn: ({ pageParam }) =>
      api<{ items: AuditEvent[]; next_before_id: number | null }>(
        `/audit-events?${buildParams(filters, pageParam)}`,
      ),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (last) => last.next_before_id ?? undefined,
  })

  const update = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }))
  const items = events.data?.pages.flatMap((p) => p.items) ?? []

  return (
    <section>
      <header className="page-header">
        <h1>{t.audit.title}</h1>
      </header>

      <div className="filters">
        <select
          value={filters.actor}
          onChange={(e) => update({ actor: e.target.value })}
          aria-label={t.audit.who}
        >
          <option value="">{t.audit.anyone}</option>
          {users.data?.items.map((u) => (
            <option key={u.id} value={u.id}>
              {u.full_name}
            </option>
          ))}
        </select>
        <select
          value={filters.action}
          onChange={(e) => update({ action: e.target.value })}
          aria-label={t.audit.action}
        >
          <option value="">{t.audit.allActions}</option>
          {Object.entries(ACTION_LABELS).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </select>
        <label className="inline-field">
          {t.audit.from}
          <input type="date" value={filters.from} onChange={(e) => update({ from: e.target.value })} />
        </label>
        <label className="inline-field">
          {t.audit.to}
          <input type="date" value={filters.to} onChange={(e) => update({ to: e.target.value })} />
        </label>
      </div>

      {events.isError && <p className="error">{t.common.error}</p>}
      {events.isPending && <p className="muted">{t.common.loading}</p>}

      {events.data && (
        <table className="table">
          <thead>
            <tr>
              <th>{t.audit.time}</th>
              <th>{t.audit.who}</th>
              <th>{t.audit.action}</th>
              <th>{t.audit.object}</th>
              <th>{t.audit.details}</th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 && (
              <tr>
                <td colSpan={5} className="muted center">
                  {t.audit.empty}
                </td>
              </tr>
            )}
            {items.map((e) => (
              <tr key={e.id}>
                <td className="nowrap">{formatAlmaty(e.occurred_at)}</td>
                <td>
                  {e.actor_name ?? <span className="muted">{t.audit.system}</span>}
                  {e.actor_role && <div className="muted small">{t.roles[e.actor_role]}</div>}
                </td>
                <td>{actionLabel(e.action)}</td>
                <td>
                  {e.entity_type === 'user' && e.entity_id
                    ? (usersById.get(e.entity_id) ?? e.entity_id)
                    : (e.entity_id ?? '—')}
                </td>
                <td className="small">
                  {describePayload(e.payload)}
                  {e.ip && <div className="muted">IP {e.ip}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {events.hasNextPage && (
        <button
          type="button"
          className="btn"
          onClick={() => void events.fetchNextPage()}
          disabled={events.isFetchingNextPage}
        >
          {t.audit.loadMore}
        </button>
      )}
    </section>
  )
}
