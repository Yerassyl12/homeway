import { useState, type FormEvent } from 'react'
import { ApiError } from '../../api/client'
import { t } from '../../strings'
import { useAuth } from './useAuth'

export function ChangePasswordPage({ onDone }: { onDone?: () => void }) {
  const { user, changePassword } = useAuth()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const clientError =
    next && next.length < 8 ? t.changePassword.tooShort
    : repeat && next !== repeat ? t.changePassword.mismatch
    : null

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (clientError) return
    setError(null)
    setBusy(true)
    try {
      await changePassword(current, next)
      onDone?.()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-screen">
      <form className="card auth-card" onSubmit={onSubmit} noValidate>
        <h1>{t.changePassword.title}</h1>
        {user?.must_change_password && <p className="hint">{t.changePassword.temporaryHint}</p>}

        <label className="field">
          <span>{t.changePassword.current}</span>
          <input
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </label>
        <label className="field">
          <span>{t.changePassword.next}</span>
          <input
            type="password"
            autoComplete="new-password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
        </label>
        <label className="field">
          <span>{t.changePassword.repeat}</span>
          <input
            type="password"
            autoComplete="new-password"
            value={repeat}
            onChange={(e) => setRepeat(e.target.value)}
          />
        </label>

        {(clientError || error) && (
          <p className="error" role="alert">
            {clientError ?? error}
          </p>
        )}

        <button
          type="submit"
          className="btn btn-primary"
          disabled={busy || !current || !next || next !== repeat || Boolean(clientError)}
        >
          {t.changePassword.submit}
        </button>
      </form>
    </div>
  )
}
