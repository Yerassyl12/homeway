import { useState } from 'react'
import { StyleSheet, Text, TextInput, View } from 'react-native'
import { ApiError } from '../../api/client'
import { Button, ErrorText, Hint, colors } from '../../components/ui'
import { t } from '../../strings'
import { answerShift, type Shift } from './api'
import { carsFor, timeLeft } from './helpers'

/** «Нужна ли сегодня развозка?» — ответ до 18:00 (после — «поздний»). */
export function AnswerCard({ shift, onChange }: { shift: Shift; onChange: (s: Shift) => void }) {
  const answered = shift.needed !== null
  const [editing, setEditing] = useState(!answered)
  const [people, setPeople] = useState(shift.expected_people ? String(shift.expected_people) : '')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const count = Number(people)
  const valid = Number.isInteger(count) && count >= 1 && count <= 200

  async function send(needed: boolean) {
    setBusy(true)
    setError(null)
    try {
      onChange(await answerShift(shift.venue_id, needed, needed ? count : null))
      setEditing(false)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t.common.error)
    } finally {
      setBusy(false)
    }
  }

  if (answered && !editing) {
    return (
      <View style={styles.card}>
        <Text style={styles.answer}>
          {shift.needed
            ? t.shift.answeredYes(shift.expected_people ?? 0, shift.cars_hint ?? 0)
            : t.shift.answeredNo}
        </Text>
        {shift.answered_late && <Text style={styles.late}>{t.shift.late}</Text>}
        {shift.can_answer ? (
          <Button title={t.shift.change} variant="secondary" onPress={() => setEditing(true)} />
        ) : (
          <Hint>{t.shift.closed}</Hint>
        )}
      </View>
    )
  }

  if (!shift.can_answer) {
    return (
      <View style={styles.card}>
        <Text style={styles.title}>{t.shift.answerTitle}</Text>
        <Hint>{t.shift.closed}</Hint>
      </View>
    )
  }

  return (
    <View style={styles.card}>
      <Text style={styles.title}>{t.shift.answerTitle}</Text>
      <Hint>{t.shift.answerDeadline(timeLeft(shift.answer_deadline))}</Hint>
      <Text style={styles.label}>{t.shift.howMany}</Text>
      <View style={styles.row}>
        <TextInput
          style={styles.input}
          value={people}
          onChangeText={(v) => setPeople(v.replace(/\D/g, '').slice(0, 3))}
          keyboardType="number-pad"
          accessibilityLabel={t.shift.howMany}
          placeholder="9"
          placeholderTextColor={colors.muted}
        />
        {valid && <Text style={styles.cars}>{t.shift.cars(carsFor(count))}</Text>}
      </View>
      {error && <ErrorText>{error}</ErrorText>}
      <Button title={t.shift.yes} busy={busy} disabled={!valid} onPress={() => void send(true)} />
      <Button title={t.shift.no} variant="secondary" disabled={busy} onPress={() => void send(false)} />
    </View>
  )
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 16,
    gap: 10,
  },
  title: { fontSize: 18, fontWeight: '700', color: colors.text },
  label: { fontSize: 14, color: colors.text },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  input: {
    width: 90,
    fontSize: 20,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    color: colors.text,
    textAlign: 'center',
  },
  cars: { fontSize: 17, fontWeight: '600', color: colors.primary },
  answer: { fontSize: 17, fontWeight: '600', color: colors.text },
  late: { fontSize: 13, color: '#9a6700' },
})
