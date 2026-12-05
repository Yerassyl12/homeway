import { useState, type FormEvent } from 'react'
import { ApiError } from '../../api/client'
import { formatPhoneInput, isCompletePhone } from '../../lib/phone'
import { t } from '../../strings'
import { createUser, type Role } from './api'

export function CreateUserDialog({
  onCreated,
  onCancel,
  fixedRole,
  title = t.createUser.title,
}: {
  onCreated: (name: string, tempPassword: string, id: string, phone: string) => void
  onCancel: () => void
  /** Роль заранее известна (например, «Добавить водителя») — выбора роли нет. */
  fixedRole?: Role
  title?: string
}) {
  const [phone, setPhone] = useState('')
  const [fullName, setFullName] = useState('')
  const [role, setRole] = useState<Role>(fixedRole ?? 'driver')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      const result = await createUser({ phone, full_name: fullName, role })
      onCreated(result.user.full_name, result.temp_password, result.user.id, result.user.phone)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="create-title">
      <form className="card modal" onSubmit={onSubmit} noValidate>
        <h2 id="create-title">{title}</h2>
        <label className="field">
          <span>{t.users.name}</span>
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} autoFocus />
        </label>
        <label className="field">
          <span>{t.users.phone}</span>
          <input
            type="tel"
            placeholder="+7 (___) ___-__-__"
            value={phone}
            onChange={(e) => setPhone((prev) => formatPhoneInput(e.target.value, prev))}
          />
        </label>
        {!fixedRole && (
          <label className="field">
            <span>{t.users.role}</span>
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              <option value="driver">{t.roles.driver}</option>
              <option value="venue_admin">{t.roles.venue_admin}</option>
              <option value="company_admin">{t.roles.company_admin}</option>
            </select>
          </label>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onCancel}>
            {t.createUser.cancel}
          </button>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || !fullName.trim() || !isCompletePhone(phone)}
          >
            {t.createUser.submit}
          </button>
        </div>
      </form>
    </div>
  )
}
