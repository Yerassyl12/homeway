import { useState } from 'react'
import { KeyboardAvoidingView, Platform, Pressable, StyleSheet, Text } from 'react-native'
import { Redirect } from 'expo-router'
import { ApiError } from '../api/client'
import { Button, ErrorText, Field, Hint, Screen, Title, colors } from '../components/ui'
import { routeFor } from '../features/auth/routing'
import { useSession } from '../features/auth/session'
import { formatPhoneInput, isCompletePhone } from '../lib/phone'
import { t } from '../strings'

export default function LoginScreen() {
  const { status, user, login } = useSession()
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (status === 'authenticated') {
    const next = routeFor(status, user)
    if (next && next !== '/login') return <Redirect href={next} />
  }

  async function submit() {
    setError(null)
    setBusy(true)
    try {
      await login(phone, password)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <KeyboardAvoidingView
      style={styles.flex}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <Screen center>
        <Text style={styles.brand}>{t.appName}</Text>
        <Hint>{t.login.subtitle}</Hint>
        <Title>{t.login.title}</Title>

        <Field
          label={t.login.phone}
          value={phone}
          onChangeText={(v) => setPhone((prev) => formatPhoneInput(v, prev))}
          keyboardType="phone-pad"
          textContentType="telephoneNumber"
          autoComplete="tel"
          placeholder="+7 (___) ___-__-__"
        />
        <Field
          label={t.login.password}
          value={password}
          onChangeText={setPassword}
          secureTextEntry={!showPassword}
          textContentType="password"
          autoCapitalize="none"
          autoCorrect={false}
        />
        <Pressable onPress={() => setShowPassword((v) => !v)} accessibilityRole="button">
          <Text style={styles.link}>
            {showPassword ? t.login.hidePassword : t.login.showPassword}
          </Text>
        </Pressable>

        {error && <ErrorText>{error}</ErrorText>}

        <Button
          title={t.login.submit}
          onPress={() => void submit()}
          busy={busy}
          disabled={!isCompletePhone(phone) || !password}
        />
      </Screen>
    </KeyboardAvoidingView>
  )
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  brand: { fontSize: 28, fontWeight: '800', color: colors.primary },
  link: { color: colors.primary, fontSize: 15 },
})
