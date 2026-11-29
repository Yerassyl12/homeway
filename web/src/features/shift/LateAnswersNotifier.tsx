import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { t } from '../../strings'
import { lateAnswers, todayShift, type LateAnswer } from './api'

const POLL_MS = 30_000

/**
 * Уведомление о поздних ответах заведений (после 18:00): счётчик у пункта меню и всплывающее
 * сообщение. Пока — опрос сервера; push на телефон — модуль notifications.
 */
export function LateAnswersNotifier({ onCount }: { onCount: (n: number) => void }) {
  const [since] = useState(() => new Date().toISOString())
  const [toasts, setToasts] = useState<LateAnswer[]>([])
  const seen = useRef(new Set<string>())
  const date = todayShift()

  const late = useQuery({
    queryKey: ['late-answers', date],
    queryFn: () => lateAnswers(date, since),
    refetchInterval: POLL_MS,
  })

  useEffect(() => {
    const items = late.data ?? []
    onCount(items.length)
    const fresh = items.filter((a) => !seen.current.has(`${a.venue_id}${a.answered_at}`))
    fresh.forEach((a) => seen.current.add(`${a.venue_id}${a.answered_at}`))
    if (fresh.length) setToasts((list) => [...list, ...fresh])
  }, [late.data, onCount])

  if (!toasts.length) return null
  return (
    <div className="toasts" role="status">
      {toasts.map((a) => (
        <div key={`${a.venue_id}${a.answered_at}`} className="toast">
          {t.shift.lateToast(a.venue_name, a.expected_people)}
          <button
            type="button"
            className="btn btn-small"
            aria-label={t.shift.close}
            onClick={() => setToasts((list) => list.filter((x) => x !== a))}
          >
            ×
          </button>
        </div>
      ))}
    </div>
  )
}
