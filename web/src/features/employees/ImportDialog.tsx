import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import { importEmployees, importTemplate, previewImport } from './api'

/** Загрузка сотрудников из Excel: файл → проверка каждой строки → добавление. */
export function ImportDialog({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [inputKey, setInputKey] = useState(0)
  const preview = useMutation({ mutationFn: previewImport })
  const add = useMutation({
    mutationFn: importEmployees,
    onSuccess: () => {
      preview.reset()
      // Пустое поле: этот же файл можно выбрать снова.
      setInputKey((k) => k + 1)
      onAdded()
    },
  })
  const download = useMutation({
    mutationFn: async () => {
      const url = URL.createObjectURL(await importTemplate())
      const link = document.createElement('a')
      link.href = url
      link.download = 'homeway-сотрудники.xlsx'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    },
  })
  const failure = preview.error ?? add.error ?? download.error
  const data = preview.data
  const busy = preview.isPending || add.isPending

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="import-title">
      <div className="card modal modal-wide">
        <h2 id="import-title">{t.employees.importTitle}</h2>
        <p className="muted">{t.employees.importHint}</p>
        <div>
          <button type="button" className="btn" onClick={() => download.mutate()}>
            {t.employees.importTemplate}
          </button>
        </div>
        <label className="field">
          <span>{t.employees.importFile}</span>
          <input
            key={inputKey}
            type="file"
            accept=".xlsx"
            disabled={busy}
            onChange={(e) => {
              const file = e.target.files?.[0]
              add.reset()
              preview.reset()
              if (file) preview.mutate(file)
            }}
          />
        </label>
        {preview.isPending && <p className="muted">{t.employees.importChecking}</p>}
        {failure && (
          <p className="error" role="alert">
            {failure instanceof ApiError ? failure.message : t.common.error}
          </p>
        )}
        {add.data && <p className="ok">{t.employees.importDone(add.data.created)}</p>}
        {data && (
          <>
            <p>{t.employees.importSummary(data.ready, data.rows.length - data.ready)}</p>
            <table className="table">
              <thead>
                <tr>
                  <th>{t.employees.importRow}</th>
                  <th>{t.employees.venue}</th>
                  <th>{t.users.name}</th>
                  <th>{t.users.phone}</th>
                  <th>{t.employees.importResult}</th>
                </tr>
              </thead>
              <tbody>
                {/* Сначала строки с ошибками: их надо исправить в файле. */}
                {[...data.rows]
                  .sort((a, b) => Number(!a.errors.length) - Number(!b.errors.length))
                  .map((r) => (
                    <tr key={r.row}>
                      <td>{r.row}</td>
                      <td>{r.venue_name || '—'}</td>
                      <td>{r.full_name || '—'}</td>
                      <td className="nowrap">{prettyPhone(r.phone)}</td>
                      <td>
                        {r.errors.map((e) => (
                          <div key={e} className="error">
                            {e}
                          </div>
                        ))}
                        {r.warnings.map((w) => (
                          <div key={w} className="warn">
                            {w}
                          </div>
                        ))}
                        {!r.errors.length && !r.warnings.length && t.employees.importOk}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </>
        )}
        <div className="modal-actions">
          <button type="button" className="btn" disabled={add.isPending} onClick={onClose}>
            {t.drivers.close}
          </button>
          {data && data.ready > 0 && (
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={() => add.mutate(data.rows)}
            >
              {t.employees.importAdd(data.ready)}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
