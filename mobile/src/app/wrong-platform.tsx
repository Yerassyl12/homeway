import { Redirect } from 'expo-router'
import { Button, Hint, Screen, Title } from '../components/ui'
import { useSession } from '../features/auth/session'
import { t } from '../strings'

export default function WrongPlatformScreen() {
  const { status, logout } = useSession()
  if (status !== 'authenticated') return <Redirect href="/" />

  return (
    <Screen center>
      <Title>{t.wrongPlatform.title}</Title>
      <Hint>{t.wrongPlatform.text}</Hint>
      <Button title={t.profile.logout} variant="secondary" onPress={() => void logout()} />
    </Screen>
  )
}
