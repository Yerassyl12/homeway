import { useLocalSearchParams, useRouter } from 'expo-router'
import { ScrollScreen } from '../../../components/ui'
import { createEmployee } from '../../../features/employees/api'
import { EmployeeForm } from '../../../features/employees/EmployeeForm'

export default function NewEmployeeScreen() {
  const { venueId } = useLocalSearchParams<{ venueId: string }>()
  const router = useRouter()
  return (
    <ScrollScreen>
      <EmployeeForm
        initial={{ fullName: '', phone: '', position: '', home: null, homeNote: '' }}
        onSubmit={async (input) => {
          await createEmployee(venueId, input)
          router.back()
        }}
      />
    </ScrollScreen>
  )
}
