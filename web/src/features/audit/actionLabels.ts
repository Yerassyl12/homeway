/** Коды событий журнала → понятный текст. Неизвестные коды показываются как есть. */
export const ACTION_LABELS: Record<string, string> = {
  'auth.login_succeeded': 'Вход в систему',
  'auth.login_failed': 'Неудачная попытка входа',
  'auth.logout': 'Выход из системы',
  'auth.password_changed': 'Пароль изменён',
  'auth.refresh_reuse_detected': 'Подозрение на кражу сессии — все сессии завершены',
  'user.created': 'Пользователь создан',
  'user.updated': 'Данные пользователя изменены',
  'user.password_reset': 'Пароль сброшен админом',
  'user.deactivated': 'Пользователь деактивирован',
  'user.activated': 'Пользователь активирован',
}

export function actionLabel(code: string): string {
  return ACTION_LABELS[code] ?? code
}

const FIELD_LABELS: Record<string, string> = {
  phone: 'телефон',
  full_name: 'имя',
  role: 'роль',
  device: 'устройство',
  via: 'через',
}

/** Краткое описание payload для таблицы: «имя: Старое → Новое; телефон: …». */
export function describePayload(payload: Record<string, unknown>): string {
  const parts: string[] = []
  const changes = payload.changes as Record<string, [unknown, unknown]> | undefined
  if (changes) {
    for (const [field, [before, after]] of Object.entries(changes)) {
      parts.push(`${FIELD_LABELS[field] ?? field}: ${String(before)} → ${String(after)}`)
    }
  }
  for (const [key, value] of Object.entries(payload)) {
    if (key === 'changes') continue
    parts.push(`${FIELD_LABELS[key] ?? key}: ${String(value)}`)
  }
  return parts.join('; ')
}
