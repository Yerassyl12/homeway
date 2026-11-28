import { Stack } from 'expo-router'
import { colors } from '../../../components/ui'
import { t } from '../../../strings'

export default function StaffLayout() {
  return (
    <Stack
      screenOptions={{
        headerTintColor: colors.primary,
        headerTitleStyle: { color: colors.text },
        headerBackButtonDisplayMode: 'minimal',
      }}
    >
      <Stack.Screen name="index" options={{ headerShown: false }} />
      <Stack.Screen name="new" options={{ title: t.employees.new }} />
      <Stack.Screen name="[id]" options={{ title: t.employees.edit }} />
    </Stack>
  )
}
