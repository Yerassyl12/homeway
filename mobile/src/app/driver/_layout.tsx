import { Tabs } from 'expo-router'
import { colors } from '../../components/ui'
import { RoleGuard } from '../../features/auth/RoleGuard'
import { t } from '../../strings'

export default function DriverLayout() {
  return (
    <RoleGuard role="driver">
      <Tabs
        screenOptions={{
          headerShown: false,
          tabBarActiveTintColor: colors.primary,
          tabBarLabelStyle: { fontSize: 13 },
          tabBarIconStyle: { display: 'none' },
        }}
      >
        <Tabs.Screen name="plan" options={{ title: t.tabs.plan }} />
        <Tabs.Screen name="archive" options={{ title: t.tabs.archive }} />
        <Tabs.Screen name="profile" options={{ title: t.tabs.profile }} />
      </Tabs>
    </RoleGuard>
  )
}
