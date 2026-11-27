import { Redirect } from 'expo-router'
import { Button, Hint, Loading, Screen, Title } from '../components/ui'
import { routeFor } from '../features/auth/routing'
import { useSession } from '../features/auth/session'
import { t } from '../strings'

/** Стартовый экран: решает, куда отправить пользователя. */
export default function Index() {
  const { status, user, restore } = useSession()

  if (status === 'offline') {
    return (
      <Screen center>
        <Title>{t.appName}</Title>
        <Hint>Нет связи с сервером. Проверьте интернет.</Hint>
        <Button title="Повторить" onPress={() => void restore()} />
      </Screen>
    )
  }

  const route = routeFor(status, user)
  if (!route) return <Loading />
  return <Redirect href={route} />
}
