import type { LocationValue } from '../../api/geo'
import { isCompletePhone } from '../../lib/phone'
import { t } from '../../strings'

export interface EmployeeForm {
  fullName: string
  phone: string
  position: string
  home: LocationValue | null
  homeNote: string
}

export type FormErrors = Partial<Record<'fullName' | 'phone' | 'home', string>>

/** Проверки до отправки на сервер — чтобы ошибка была у поля, а не после ожидания. */
export function validateEmployee(form: EmployeeForm): FormErrors {
  const errors: FormErrors = {}
  if (!form.fullName.trim()) errors.fullName = t.employees.nameRequired
  if (!isCompletePhone(form.phone)) errors.phone = t.employees.phoneRequired
  if (!form.home) errors.home = t.employees.homeRequired
  return errors
}

export function toInput(form: EmployeeForm) {
  if (!form.home) throw new Error('validateEmployee должна пройти до toInput')
  return {
    full_name: form.fullName.trim(),
    phone: form.phone,
    position: form.position.trim() || null,
    home: form.home,
    home_note: form.homeNote.trim() || null,
  }
}
