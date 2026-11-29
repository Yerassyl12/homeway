import { useState } from 'react'
import {
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  View,
} from 'react-native'
import { ApiError } from '../../api/client'
import type { LocationValue } from '../../api/geo'
import { LocationField } from '../../components/LocationField'
import { Button, ErrorText, Field, colors } from '../../components/ui'
import { t } from '../../strings'
import type { ItemChange, ShiftItem } from './api'
import { isTime, rememberTime, suggestedTime } from './helpers'

/** Окно на галочку: время выхода (быстрые кнопки), разовый адрес; для отмеченного — «не едет». */
export function TimeSheet({
  name,
  item,
  quickTimes,
  canRemove,
  onSave,
  onRemove,
  onClose,
}: {
  name: string
  item: ShiftItem | null
  quickTimes: string[]
  canRemove: boolean
  onSave: (change: ItemChange) => Promise<void>
  onRemove: () => Promise<void>
  onClose: () => void
}) {
  const initial = item?.exit_time ?? suggestedTime(quickTimes)
  const [time, setTime] = useState(initial)
  const [custom, setCustom] = useState(quickTimes.includes(initial) ? '' : initial)
  const [useOverride, setUseOverride] = useState(item?.override ?? false)
  const [override, setOverride] = useState<LocationValue | null>(
    item?.override ? { point: item.point, source: 'coordinates' } : null,
  )
  const [note, setNote] = useState(item?.override_note ?? '')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const chosen = custom.trim() || time

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
      setBusy(false)
    }
  }

  function save() {
    if (!isTime(chosen)) return setError(t.shift.badTime)
    if (useOverride && !override) return setError(t.shift.overrideRequired)
    rememberTime(chosen)
    void run(() =>
      onSave({
        exit_time: chosen,
        override: useOverride ? override : null,
        override_note: useOverride ? note.trim() || null : null,
      }),
    )
  }

  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <ScrollView contentContainerStyle={styles.sheet} keyboardShouldPersistTaps="handled">
          <Text style={styles.name}>{name}</Text>
          <Text style={styles.title}>{t.shift.timeTitle}</Text>
          <View style={styles.chips}>
            {quickTimes.map((q) => {
              const active = !custom.trim() && time === q
              return (
                <Pressable
                  key={q}
                  accessibilityRole="button"
                  accessibilityState={{ selected: active }}
                  onPress={() => {
                    setTime(q)
                    setCustom('')
                  }}
                  style={[styles.chip, active && styles.chipActive]}
                >
                  <Text style={[styles.chipText, active && styles.chipTextActive]}>{q}</Text>
                </Pressable>
              )
            })}
          </View>
          <Field
            label={t.shift.otherTime}
            value={custom}
            onChangeText={setCustom}
            placeholder="05:00"
            keyboardType="numbers-and-punctuation"
          />

          <View style={styles.switchRow}>
            <Text style={styles.switchLabel}>{t.shift.overrideSwitch}</Text>
            <Switch value={useOverride} onValueChange={setUseOverride} />
          </View>
          {useOverride && (
            <>
              <LocationField label={t.shift.overrideLabel} value={override} onChange={setOverride} />
              <Field label={t.shift.overrideNote} value={note} onChangeText={setNote} />
            </>
          )}

          {error && <ErrorText>{error}</ErrorText>}
          <Button title={t.shift.saveItem} busy={busy} onPress={save} />
          {item && canRemove && (
            <Button
              title={t.shift.removeItem}
              variant="danger"
              disabled={busy}
              onPress={() => void run(onRemove)}
            />
          )}
          <Button title={t.shift.cancel} variant="secondary" disabled={busy} onPress={onClose} />
        </ScrollView>
      </KeyboardAvoidingView>
    </Modal>
  )
}

const styles = StyleSheet.create({
  flex: { flex: 1, backgroundColor: colors.bg },
  sheet: { padding: 20, gap: 14 },
  name: { fontSize: 22, fontWeight: '700', color: colors.text },
  title: { fontSize: 16, color: colors.muted },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    minWidth: 72,
    alignItems: 'center',
    paddingVertical: 12,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  chipActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { fontSize: 17, color: colors.text, fontVariant: ['tabular-nums'] },
  chipTextActive: { color: '#fff', fontWeight: '700' },
  switchRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  switchLabel: { fontSize: 16, color: colors.text },
})
