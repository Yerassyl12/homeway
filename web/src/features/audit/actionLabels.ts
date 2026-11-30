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
  'venue.created': 'Заведение добавлено',
  'venue.updated': 'Заведение изменено',
  'venue.deactivated': 'Заведение отключено',
  'venue.activated': 'Заведение включено',
  'venue.admins_changed': 'Изменены админы заведения',
  'employee.created': 'Сотрудник добавлен',
  'employee.updated': 'Сотрудник изменён',
  'employee.deactivated': 'Сотрудник убран из списка',
  'employee.activated': 'Сотрудник возвращён в список',
  'driver_profile.updated': 'Профиль водителя изменён',
  'vehicle.updated': 'Машина изменена',
  'vehicle.photo_updated': 'Фото машины обновлено',
  'shift.answered': 'Ответ «нужна ли развозка»',
  'shift.item_added': 'Человек добавлен в смену',
  'shift.item_updated': 'Изменены данные человека на смену',
  'shift.item_cancelled': 'Человек снят со смены',
  'shift.driver_absent': 'Водитель отмечен «не работает»',
  'shift.driver_back': 'Водитель снова работает в смену',
  'shift.driver_target': 'Изменено число рейсов водителя на смену',
  'driver.assigned': 'Водитель закреплён',
  'driver.unassigned': 'Закрепление водителя снято',
  'plan.preliminary_built': 'Построен предварительный план',
  'plan.final_built': 'Построен окончательный план',
  'plan.published': 'План опубликован',
  'plan.edits_published': 'Ручные правки плана опубликованы',
  'plan.edits_discarded': 'Ручные правки плана отменены',
  'plan.recommendation_applied': 'Применена рекомендация',
  'trip.stopped': 'Водитель не может продолжать рейс',
  'trip.stop_resolved': 'Сообщение «не могу продолжать» решено',
  'trip.step_by_admin': 'Админ изменил шаг рейса',
  'company.contact_changed': 'Изменён номер админа для водителей',
  'plan.nobody_came': 'Рейс отменён: никто не вышел',
  'road_closure.created': 'Отмечено перекрытие дороги',
  'road_closure.ended': 'Перекрытие снято',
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
  name: 'название',
  kind: 'тип',
  address_text: 'адрес',
  pickup: 'точка забора',
  pickup_note: 'подсказка',
  home: 'дом (≈100 м)',
  home_note: 'подсказка',
  position: 'должность',
  location_source: 'источник точки',
  preferred_venues: 'закреплённые заведения',
  notes: 'заметки',
  plate: 'госномер',
  make_model: 'марка',
  color: 'цвет',
  seats: 'мест',
  added: 'добавлены',
  removed: 'убраны',
  venue_id: 'заведение',
  driver_id: 'водитель',
  bytes: 'размер, байт',
  center: 'место',
  radius_m: 'радиус, м',
  reason: 'причина',
  ends_at: 'до',
  source: 'кто отметил',
}

/** Значение для людей: точка — «43.253, 76.925», пусто — «—», списки — через запятую. */
export function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.length ? value.map(formatValue).join(', ') : '—'
  if (typeof value === 'object') {
    const v = value as Record<string, unknown>
    if (typeof v.lat === 'number' && typeof v.lon === 'number') return `${v.lat}, ${v.lon}`
    return Object.entries(v)
      .map(([k, x]) => `${FIELD_LABELS[k] ?? k}: ${formatValue(x)}`)
      .join(', ')
  }
  return String(value)
}

/** Краткое описание payload для таблицы: «имя: Старое → Новое; телефон: …». */
export function describePayload(payload: Record<string, unknown>): string {
  const parts: string[] = []
  const changes = payload.changes as Record<string, unknown> | undefined
  if (changes) {
    for (const [field, change] of Object.entries(changes)) {
      const label = FIELD_LABELS[field] ?? field
      // Обычно [было, стало]; для списков — {added, removed}.
      if (Array.isArray(change) && change.length === 2) {
        parts.push(`${label}: ${formatValue(change[0])} → ${formatValue(change[1])}`)
      } else {
        parts.push(`${label}: ${formatValue(change)}`)
      }
    }
  }
  for (const [key, value] of Object.entries(payload)) {
    if (key === 'changes') continue
    parts.push(`${FIELD_LABELS[key] ?? key}: ${formatValue(value)}`)
  }
  return parts.join('; ')
}
