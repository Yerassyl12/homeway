import type { ReactNode } from 'react'
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'

export const colors = {
  bg: '#f5f6f8',
  surface: '#ffffff',
  text: '#1c2430',
  muted: '#6b7686',
  border: '#e2e6ec',
  primary: '#1f6feb',
  danger: '#c93c37',
}

export function Screen({ children, center }: { children: ReactNode; center?: boolean }) {
  return (
    <SafeAreaView style={[styles.screen, center && styles.center]}>
      <View style={styles.inner}>{children}</View>
    </SafeAreaView>
  )
}

/** Экран с прокруткой — для форм, которые не влезают по высоте. */
export function ScrollScreen({ children, top }: { children: ReactNode; top?: boolean }) {
  return (
    <SafeAreaView
      style={styles.screen}
      edges={top ? ['top', 'left', 'right'] : ['left', 'right', 'bottom']}
    >
      <ScrollView contentContainerStyle={styles.inner} keyboardShouldPersistTaps="handled">
        {children}
      </ScrollView>
    </SafeAreaView>
  )
}

export function Title({ children }: { children: ReactNode }) {
  return <Text style={styles.title}>{children}</Text>
}

export function Hint({ children }: { children: ReactNode }) {
  return <Text style={styles.hint}>{children}</Text>
}

export function ErrorText({ children }: { children: ReactNode }) {
  return (
    <Text style={styles.error} accessibilityRole="alert">
      {children}
    </Text>
  )
}

export function Field({ label, ...props }: { label: string } & TextInputProps) {
  return (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      <TextInput
        style={styles.input}
        placeholderTextColor={colors.muted}
        accessibilityLabel={label}
        {...props}
      />
    </View>
  )
}

export function Button({
  title,
  onPress,
  disabled,
  busy,
  variant = 'primary',
}: {
  title: string
  onPress: () => void
  disabled?: boolean
  busy?: boolean
  variant?: 'primary' | 'secondary' | 'danger'
}) {
  const inactive = disabled || busy
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: inactive }}
      onPress={onPress}
      disabled={inactive}
      style={({ pressed }) => [
        styles.button,
        variant === 'primary' ? styles.buttonPrimary : styles.buttonSecondary,
        inactive && styles.buttonDisabled,
        pressed && !inactive && styles.buttonPressed,
      ]}
    >
      {busy ? (
        <ActivityIndicator color={variant === 'primary' ? '#fff' : colors.primary} />
      ) : (
        <Text
          style={[
            styles.buttonText,
            variant === 'primary' && styles.buttonTextPrimary,
            variant === 'danger' && styles.buttonTextDanger,
          ]}
        >
          {title}
        </Text>
      )}
    </Pressable>
  )
}

export function Loading() {
  return (
    <Screen center>
      <ActivityIndicator size="large" color={colors.primary} />
    </Screen>
  )
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  center: { justifyContent: 'center' },
  inner: { padding: 20, gap: 14 },
  title: { fontSize: 24, fontWeight: '700', color: colors.text },
  hint: { fontSize: 15, color: colors.muted, lineHeight: 21 },
  error: { fontSize: 15, color: colors.danger },
  field: { gap: 6 },
  label: { fontSize: 14, color: colors.text },
  input: {
    fontSize: 17,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    backgroundColor: colors.surface,
    color: colors.text,
  },
  button: {
    minHeight: 50,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 16,
  },
  buttonPrimary: { backgroundColor: colors.primary },
  buttonSecondary: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  buttonDisabled: { opacity: 0.5 },
  buttonPressed: { opacity: 0.8 },
  buttonText: { fontSize: 17, fontWeight: '600', color: colors.text },
  buttonTextPrimary: { color: '#fff' },
  buttonTextDanger: { color: colors.danger },
})
