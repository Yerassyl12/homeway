import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { t } from '../../strings'
import { todayShift } from '../shift/api'
import { getLive } from './api'

/** «Не могу продолжать» видно на любой странице, пока админ не решит вопрос. */
export function StopNotifier() {
  const date = todayShift()
  const live = useQuery({
    queryKey: ['live', date],
    queryFn: () => getLive(date),
    refetchInterval: 15_000,
    retry: false,
  })
  const stopped = live.data?.alerts?.filter((a) => a.kind === 'stopped') ?? []
  if (stopped.length === 0) return null
  return (
    <div className="stop-banner" role="alert">
      {stopped.map((a) => (
        <div key={a.run_id}>{a.text}</div>
      ))}
      <Link className="btn btn-small" to="/shift">
        {t.runs.open}
      </Link>
    </div>
  )
}
