import { useState } from 'react'
import { Alert } from 'react-native'
import { Redirect, useRouter } from 'expo-router'
import { ApiError } from '../api/client'
import { Button, ErrorText, Field, Hint, Screen, Title } from '../components/ui'
import { routeFor } from '../features/auth/routing'
import { useSession } from '../features/auth/session'
import { t } from '../strings'

export default function ChangePasswordScreen() {
  const { status, user, changePassword } = useSession()
  const router = useRouter()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (status !== 'authenticated' || !user) return <Redirect href="/" />

  const forced = user.must_change_password
  const clientError =
    next && next.length < 8 ? t.changePassword.tooShort
    : repeat && next !== repeat ? t.changePassword.mismatch
    : null

  async function submit() {
    setError(null)
    setBusy(true)
    try {
      await changePassword(current, next)
      if (forced) {
        const home = routeFor('authenticated', { ...user!, must_change_password: false })
        if (home) router.replace(home)
      } else {
        Alert.alert(t.changePassword.done)
        router.back()
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Screen>
      <Title>{t.changePassword.title}</Title>
      {forced && <Hint>{t.changePassword.temporaryHint}</Hint>}
      <Field
        label={t.changePassword.current}
        value={current}
        onChangeText={setCurrent}
        secureTextEntry
        autoCapitalize="none"
      />
      <Field
        label={t.changePassword.next}
        value={next}
        onChangeText={setNext}
        secureTextEntry
        autoCapitalize="none"
        textContentType="newPassword"
      />
      <Field
        label={t.changePassword.repeat}
        value={repeat}
        onChangeText={setRepeat}
        secureTextEntry
        autoCapitalize="none"
        textContentType="newPassword"
      />
      {(clientError || error) && <ErrorText>{clientError ?? error}</ErrorText>}
      <Button
        title={t.changePassword.submit}
        onPress={() => void submit()}
        busy={busy}
        disabled={!current || !next || next !== repeat || Boolean(clientError)}
      />
      {!forced && (
        <Button title={t.changePassword.back} variant="secondary" onPress={() => router.back()} />
      )}
    </Screen>
  )
}
