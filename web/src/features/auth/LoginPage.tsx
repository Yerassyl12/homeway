import { useState, type FormEvent } from 'react'
import { ApiError } from '../../api/client'
import { formatPhoneInput, isCompletePhone } from '../../lib/phone'
import { t } from '../../strings'
import { useAuth } from './useAuth'

export function LoginPage() {
  const { login } = useAuth()
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await login(phone, password)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-screen">
      <form className="card auth-card" onSubmit={onSubmit} noValidate>
        <div className="brand">
          <span className="brand-name">{t.appName}</span>
          <span className="brand-sub">{t.appSubtitle}</span>
        </div>
        <h1>{t.login.title}</h1>

        <label className="field">
          <span>{t.login.phone}</span>
          <input
            type="tel"
            inputMode="tel"
            autoComplete="username"
            placeholder="+7 (___) ___-__-__"
            value={phone}
            onChange={(e) => setPhone((prev) => formatPhoneInput(e.target.value, prev))}
            autoFocus
          />
        </label>

        <label className="field">
          <span>{t.login.password}</span>
          <input
            type={showPassword ? 'text' : 'password'}
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={showPassword}
            onChange={(e) => setShowPassword(e.target.checked)}
          />
          {t.login.showPassword}
        </label>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}

        <button
          type="submit"
          className="btn btn-primary"
          disabled={busy || !isCompletePhone(phone) || !password}
        >
          {busy ? t.login.submitting : t.login.submit}
        </button>
      </form>
    </div>
  )
}
