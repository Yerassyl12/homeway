import { useEffect, useState } from 'react'
import { Alert } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { ApiError } from '../../../api/client'
import { Button, ErrorText, Loading, ScrollScreen } from '../../../components/ui'
import { getEmployee, removeEmployee, updateEmployee, type Employee } from '../../../features/employees/api'
import { EmployeeForm } from '../../../features/employees/EmployeeForm'
import { prettyPhone } from '../../../lib/phone'
import { t } from '../../../strings'

export default function EditEmployeeScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const router = useRouter()
  const [employee, setEmployee] = useState<Employee | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    getEmployee(id).then(
      (e) => !cancelled && setEmployee(e),
      (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : t.common.error),
    )
    return () => {
      cancelled = true
    }
  }, [id])

  if (error) {
    return (
      <ScrollScreen>
        <ErrorText>{error}</ErrorText>
      </ScrollScreen>
    )
  }
  if (!employee) return <Loading />

  const confirmRemove = () =>
    Alert.alert(t.employees.removeTitle, t.employees.removeText(employee.full_name), [
      { text: t.employees.cancel, style: 'cancel' },
      {
        text: t.employees.remove,
        style: 'destructive',
        onPress: () =>
          void removeEmployee(employee.id).then(
            () => router.back(),
            (e: unknown) => setError(e instanceof ApiError ? e.message : t.common.error),
          ),
      },
    ])

  return (
    <ScrollScreen>
      <EmployeeForm
        initial={{
          fullName: employee.full_name,
          phone: prettyPhone(employee.phone),
          position: employee.position ?? '',
          home: {
            point: employee.home,
            source: employee.location_source,
            link: employee.source_link,
          },
          homeNote: employee.home_note ?? '',
        }}
        onSubmit={async (input) => {
          await updateEmployee(employee.id, input)
          router.back()
        }}
      />
      <Button title={t.employees.remove} variant="danger" onPress={confirmRemove} />
    </ScrollScreen>
  )
}
