import { useState } from 'react'
import { t } from '../../strings'

/** Показывает временный пароль один раз. После закрытия родитель забывает пароль. */
export function TempPasswordDialog({
  name,
  password,
  onClose,
}: {
  name: string
  password: string
  onClose: () => void
}) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(password)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="temp-title">
      <div className="card modal">
        <h2 id="temp-title">{t.tempPassword.title}</h2>
        <p className="muted">{name}</p>
        <div className="temp-password" data-testid="temp-password">
          {password}
        </div>
        <p className="hint">{t.tempPassword.hint}</p>
        <div className="modal-actions">
          <button type="button" className="btn" onClick={copy}>
            {copied ? t.tempPassword.copied : t.tempPassword.copy}
          </button>
          <button type="button" className="btn btn-primary" onClick={onClose}>
            {t.tempPassword.close}
          </button>
        </div>
      </div>
    </div>
  )
}
