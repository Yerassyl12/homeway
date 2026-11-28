/**
 * Маска «+7 (701) 123-45-67». Сервер всё равно нормализует номер сам.
 *
 * Казахстанские мобильные начинаются на 7, поэтому первая «7» неоднозначна:
 * - значение уже в нашем формате («+7 …») → всё после «+7» — номер;
 * - 11+ цифр, начинается с 7 или 8 → первая цифра — код страны;
 * - начинается с 8 → 8 — код страны (так в Казахстане набирают по привычке);
 * - иначе (например «701…») → это уже сам номер.
 *
 * `previous` — значение поля до правки. Если Backspace стёр только скобку, пробел или дефис,
 * стираем и цифру перед ним — иначе маска вернёт символ обратно и поле не очистить.
 */
export function formatPhoneInput(raw: string, previous = ''): string {
  if (previous && raw.length < previous.length) {
    const before = previous.replace(/\D/g, '')
    if (raw.replace(/\D/g, '') === before) raw = before.length > 1 ? `+${before.slice(0, -1)}` : ''
  }
  const trimmed = raw.trim()
  const digits = trimmed.replace(/\D/g, '')
  if (!digits) return ''

  let national: string
  if (trimmed.startsWith('+7')) {
    national = digits.slice(1)
  } else if (digits.length >= 11 && (digits[0] === '7' || digits[0] === '8')) {
    national = digits.slice(1)
  } else if (digits[0] === '8') {
    national = digits.slice(1)
  } else {
    national = digits
  }
  const n = national.slice(0, 10)

  let out = '+7'
  if (n.length > 0) out += ` (${n.slice(0, 3)}`
  if (n.length >= 3) out += ')'
  if (n.length > 3) out += ` ${n.slice(3, 6)}`
  if (n.length > 6) out += `-${n.slice(6, 8)}`
  if (n.length > 8) out += `-${n.slice(8, 10)}`
  return out
}

export function isCompletePhone(formatted: string): boolean {
  return formatted.replace(/\D/g, '').length === 11
}

/** «+77011234567» → «+7 (701) 123-45-67» для показа в таблицах. */
export function prettyPhone(e164: string): string {
  return formatPhoneInput(e164)
}
