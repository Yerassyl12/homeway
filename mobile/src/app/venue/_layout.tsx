import { Tabs } from 'expo-router'
import { colors } from '../../components/ui'
import { RoleGuard } from '../../features/auth/RoleGuard'
import { t } from '../../strings'

export default function VenueLayout() {
  return (
    <RoleGuard role="venue_admin">
      <Tabs
        screenOptions={{
          headerShown: false,
          tabBarActiveTintColor: colors.primary,
          tabBarLabelStyle: { fontSize: 13 },
          tabBarIconStyle: { display: 'none' },
        }}
      >
        <Tabs.Screen name="staff" options={{ title: t.tabs.staff }} />
        <Tabs.Screen name="shift" options={{ title: t.tabs.night }} />
        <Tabs.Screen name="archive" options={{ title: t.tabs.archive }} />
        <Tabs.Screen name="profile" options={{ title: t.tabs.profile }} />
      </Tabs>
    </RoleGuard>
  )
}
