import { useState } from 'react'
import { ApiError } from '../../api/client'
import { LocationField } from '../../components/LocationField'
import { Button, ErrorText, Field } from '../../components/ui'
import { formatPhoneInput } from '../../lib/phone'
import { t } from '../../strings'
import { toInput, validateEmployee, type EmployeeForm as Form, type FormErrors } from './validation'
import type { EmployeeInput } from './api'

/** Форма сотрудника: имя, телефон, должность, точка дома, подсказка водителю. */
export function EmployeeForm({
  initial,
  onSubmit,
}: {
  initial: Form
  onSubmit: (input: EmployeeInput) => Promise<void>
}) {
  const [form, setForm] = useState(initial)
  const [errors, setErrors] = useState<FormErrors>({})
  const [serverError, setServerError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const set = <K extends keyof Form>(key: K, value: Form[K]) =>
    setForm((f) => ({ ...f, [key]: value }))

  async function submit() {
    const found = validateEmployee(form)
    setErrors(found)
    setServerError(null)
    if (Object.keys(found).length) return
    setBusy(true)
    try {
      await onSubmit(toInput(form))
    } catch (e) {
      setServerError(e instanceof ApiError ? e.message : t.common.error)
      setBusy(false)
    }
  }

  return (
    <>
      <Field
        label={t.employees.name}
        value={form.fullName}
        onChangeText={(v) => set('fullName', v)}
        autoCapitalize="words"
        textContentType="name"
      />
      {errors.fullName && <ErrorText>{errors.fullName}</ErrorText>}
      <Field
        label={t.employees.phone}
        value={form.phone}
        onChangeText={(v) => set('phone', formatPhoneInput(v, form.phone))}
        keyboardType="phone-pad"
        placeholder="+7 (___) ___-__-__"
      />
      {errors.phone && <ErrorText>{errors.phone}</ErrorText>}
      <Field
        label={t.employees.position}
        value={form.position}
        onChangeText={(v) => set('position', v)}
        placeholder={t.employees.positionPlaceholder}
      />
      <LocationField
        label={t.employees.home}
        value={form.home}
        onChange={(v) => set('home', v)}
      />
      {errors.home && <ErrorText>{errors.home}</ErrorText>}
      <Field
        label={t.employees.homeNote}
        value={form.homeNote}
        onChangeText={(v) => set('homeNote', v)}
        placeholder={t.employees.homeNotePlaceholder}
      />
      {serverError && <ErrorText>{serverError}</ErrorText>}
      <Button title={t.employees.save} busy={busy} onPress={() => void submit()} />
    </>
  )
}
