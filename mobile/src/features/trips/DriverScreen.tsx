import { useState } from 'react'
import { ActivityIndicator, Alert, Modal, Pressable, StyleSheet, Text, View } from 'react-native'
import { useSession } from '../auth/session'
import { Button, ErrorText, Field, Hint, ScrollScreen, Title, colors } from '../../components/ui'
import { prettyPhone } from '../../lib/phone'
import { t } from '../../strings'
import { shiftTitle } from '../shift/helpers'
import { access, start, type Access } from '../gps/tracker'
import { GpsGate } from '../gps/GpsGate'
import { call, open2gis, openLink, openSettings, takePhoto } from './device'
import {
  countdown,
  currentShift,
  currentTrip,
  hhmm,
  isActive,
  departLink,
  routeLink,
  toDrop,
  undoable,
  waiting,
} from './logic'
import type { Kind, Trip } from './types'
import { useDriverShift, useNow } from './useDriverShift'

const s = t.trips

function Person({
  stop,
  checked,
  onToggle,
  step,
  order,
}: {
  stop: Trip['stops'][number]
  checked: boolean
  onToggle: () => void
  step: Trip['step']
  /** Номер в порядке высадки (1, 2, 3…); null — не показывать. */
  order: number | null
}) {
  return (
    <View style={styles.person}>
      {step === 'waiting' && (
        <Pressable
          accessibilityRole="checkbox"
          accessibilityState={{ checked }}
          accessibilityLabel={s.cameLabel(stop.full_name)}
          onPress={onToggle}
          hitSlop={8}
          style={[styles.check, checked && styles.checkOn]}
        >
          <Text style={styles.checkMark}>{checked ? '✓' : ''}</Text>
        </Pressable>
      )}
      <View style={styles.grow}>
        <Text style={styles.name}>
          {order !== null ? `${order}. ` : ''}
          {stop.full_name}
          {step === 'driving' && stop.came === false ? ` — ${s.didNotCome}` : ''}
          {stop.dropped_at ? ` — ${s.droppedAt(hhmm(stop.dropped_at))}` : ''}
        </Text>
        {order !== null && !stop.dropped_at && stop.came !== false ? (
          <Text style={styles.small}>{s.dropEta(hhmm(stop.eta))}</Text>
        ) : null}
        {stop.note ? <Text style={styles.small}>{stop.note}</Text> : null}
        {stop.phone ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={s.callTo(stop.full_name)}
            onPress={() => void call(stop.phone ?? '')}
            hitSlop={8}
          >
            <Text style={styles.link}>{prettyPhone(stop.phone)}</Text>
          </Pressable>
        ) : null}
      </View>
      {step === 'driving' && stop.came !== false && !stop.dropped_at && (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={s.routeTo(stop.full_name)}
          onPress={() => void open2gis(stop.point)}
          style={styles.gis}
        >
          <Text style={styles.gisText}>2GIS</Text>
        </Pressable>
      )}
    </View>
  )
}

function StopModal({
  visible,
  onSend,
  onClose,
}: {
  visible: boolean
  onSend: (reason: string) => void
  onClose: () => void
}) {
  const [reason, setReason] = useState('')
  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      <ScrollScreen top>
        <Title>{s.stopTitle}</Title>
        <Hint>{s.stopHint}</Hint>
        {s.reasons.map((r) => (
          <Button key={r} title={r} variant="secondary" onPress={() => onSend(r)} />
        ))}
        <Field label={s.otherReason} value={reason} onChangeText={setReason} maxLength={300} />
        <Button title={s.send} disabled={!reason.trim()} onPress={() => onSend(reason.trim())} />
        <Button title={t.common.cancel} variant="secondary" onPress={onClose} />
      </ScrollScreen>
    </Modal>
  )
}

/** Экран водителя: текущий рейс крупно, одна главная кнопка, остальные рейсы списком. */
export function DriverScreen() {
  const { user } = useSession()
  const userId = user?.id ?? ''
  const d = useDriverShift(userId)
  const now = useNow()
  const [marks, setMarks] = useState<{ run: string; came: string[] }>({ run: '', came: [] })
  const [stopping, setStopping] = useState(false)
  const [busy, setBusy] = useState(false)
  const [gate, setGate] = useState<{ state: Exclude<Access, 'ok'>; trip: Trip } | null>(null)

  const trip = currentTrip(d.trips)
  const rest = d.trips.filter((x) => x.run_id !== trip?.run_id)
  // Следующий рейс — после текущего: маршрут в 2GIS заканчивается на его заведении.
  const next =
    trip && rest.find((x) => x.step === null && new Date(x.arrive_at) > new Date(trip.arrive_at))
  const came = trip && marks.run === trip.run_id ? marks.came : []
  const last = undoable(d.queue, now)
  const unsent = d.queue.filter((p) => new Date(p.send_after).getTime() <= now).length
  const date = d.shift?.shift_date ?? currentShift(new Date(now))

  const press = (run: string, kind: Kind, extra = {}) => void d.box.press(run, kind, extra)

  async function arrive(x: Trip) {
    setBusy(true)
    try {
      const photo = await takePhoto(userId, x.run_id)
      if (photo === 'denied') {
        Alert.alert(s.cameraTitle, s.cameraText, [
          { text: t.common.cancel, style: 'cancel' },
          { text: s.openSettings, onPress: () => void openSettings() },
        ])
      } else if (photo) {
        await d.box.press(x.run_id, 'arrive', { photo })
      }
    } catch {
      Alert.alert(s.cameraTitle, t.common.error)
    } finally {
      setBusy(false)
    }
  }

  /** Смену без GPS не начать: сначала разрешения, потом «Еду на точку». */
  async function head(x: Trip) {
    const state = await access()
    if (state !== 'ok') return setGate({ state, trip: x })
    await start()
    press(x.run_id, 'head')
    void open2gis(x.pickup)
  }

  const toggle = (x: Trip, item: string) =>
    setMarks({
      run: x.run_id,
      came: came.includes(item) ? came.filter((i) => i !== item) : [...came, item],
    })

  function action(x: Trip) {
    if (x.step === null) return <Button title={s.head} onPress={() => void head(x)} />
    if (x.step === 'heading') {
      return (
        <>
          <Button title={s.arrive} busy={busy} onPress={() => void arrive(x)} />
          <Button title={s.route} variant="secondary" onPress={() => void open2gis(x.pickup)} />
        </>
      )
    }
    if (x.step === 'waiting') {
      const w = waiting(x, came, now)
      const left = countdown(x.wait_until, now)
      return (
        <>
          <Text style={styles.timer} accessibilityRole="timer">
            {now < new Date(x.meeting_at).getTime()
              ? s.waitStarts(hhmm(x.meeting_at))
              : left
                ? s.waitLeft(left)
                : s.waitOver}
          </Text>
          {!w.canDepart && !w.canNobody && <Hint>{came.length ? s.notAllYet : s.markWhoCame}</Hint>}
          {w.canNobody ? (
            <Button
              title={s.nobody}
              variant="danger"
              onPress={() =>
                Alert.alert(s.nobody, s.nobodyText, [
                  { text: t.common.cancel, style: 'cancel' },
                  { text: s.nobodyConfirm, style: 'destructive', onPress: () => press(x.run_id, 'nobody') },
                ])
              }
            />
          ) : (
            <Button
              title={s.depart(came.length, x.stops.length)}
              disabled={!w.canDepart}
              onPress={() => {
                press(x.run_id, 'depart', { came })
                void openLink(departLink(x, came, next ?? null)) // сразу весь маршрут с остановками
              }}
            />
          )}
        </>
      )
    }
    // Высадку отмечает GPS, рейс закроется сам. Кнопка — запасная, на случай если GPS подвёл.
    return (
      <>
        <Hint>{s.autoDrop}</Hint>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={s.finish}
          hitSlop={8}
          onPress={() =>
            Alert.alert(s.finish, s.finishConfirm, [
              { text: t.common.cancel, style: 'cancel' },
              { text: s.finish, onPress: () => press(x.run_id, 'finish') },
            ])
          }
          style={styles.spare}
        >
          <Text style={styles.spareText}>{s.finishSpare}</Text>
        </Pressable>
      </>
    )
  }

  return (
    <ScrollScreen top>
      <Title>{s.title(shiftTitle(date))}</Title>
      {(d.offline || unsent > 0) && (
        <View style={styles.banner}>
          <Text style={styles.bannerText}>
            {d.offline ? s.offline : s.sending}
            {unsent > 0 ? ` ${s.unsent(unsent)}` : ''}
          </Text>
        </View>
      )}
      {d.error && <ErrorText>{d.error}</ErrorText>}
      {d.notices.length > 0 && (
        <View style={styles.banner}>
          {d.notices.map((n, i) => (
            <Text key={i} style={styles.bannerText}>
              {n}
            </Text>
          ))}
          <Button title={s.ok} variant="secondary" onPress={d.clearNotices} />
        </View>
      )}
      {d.shift && d.shift.changes.length > 0 && (
        <View style={styles.changed}>
          <Text style={styles.changedTitle}>{s.planChanged}</Text>
          {d.shift.changes.map((c) => (
            <Text key={c} style={styles.name}>
              {c}
            </Text>
          ))}
          <Button title={s.ok} onPress={() => void d.confirm()} />
        </View>
      )}
      {last && (
        <View style={styles.undo}>
          <Text style={styles.grow}>{s.pressed[last.kind]}</Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={s.undo}
            hitSlop={10}
            onPress={() => void d.box.undo()}
          >
            <Text style={styles.link}>
              {s.undo} ({Math.max(1, Math.ceil((new Date(last.send_after).getTime() - now) / 1000))})
            </Text>
          </Pressable>
        </View>
      )}

      {!d.shift && !d.error && !d.offline && <ActivityIndicator color={colors.primary} />}
      {!d.shift && d.offline && <Hint>{s.noSaved}</Hint>}
      {d.shift && !d.shift.published && (
        <Hint>{d.shift.trips_count === null ? s.noPlan : s.countOnly(d.shift.trips_count)}</Hint>
      )}
      {d.shift?.published && d.trips.length === 0 && <Hint>{s.noTrips}</Hint>}
      {d.shift?.published && d.trips.length > 0 && !trip && <Hint>{s.allDone}</Hint>}

      {trip && (
        <View style={styles.card}>
          <Text style={styles.small}>{s.step[trip.step ?? 'planned']}</Text>
          <Text style={styles.venue}>{trip.venue_name}</Text>
          {trip.step !== 'driving' && (
            <>
              <Text style={styles.big}>{s.meeting(hhmm(trip.meeting_at))}</Text>
              <Text style={styles.small}>{s.beThere(hhmm(trip.arrive_at))}</Text>
              {trip.pickup_note ? <Text style={styles.small}>{trip.pickup_note}</Text> : null}
            </>
          )}
          {trip.stopped && <ErrorText>{s.stopSent}</ErrorText>}
          {(trip.step === 'waiting' || trip.step === 'driving') && (
            <Text style={styles.section}>{s.dropOrder}</Text>
          )}
          {trip.stops.map((stop, i) => (
            <Person
              key={stop.item_id}
              order={trip.step === 'waiting' || trip.step === 'driving' ? i + 1 : null}
              stop={stop}
              step={trip.step}
              checked={came.includes(stop.item_id)}
              onToggle={() => toggle(trip, stop.item_id)}
            />
          ))}
          {(trip.step === 'waiting' || trip.step === 'driving') && toDrop(trip).length > 0 && (
            <Button
              title={s.fullRoute}
              variant="secondary"
              onPress={() => void openLink(routeLink(trip, next ?? null))}
            />
          )}
          {action(trip)}
          {isActive(trip.step) && (
            <>
              <Button title={s.stop} variant="danger" onPress={() => setStopping(true)} />
              {trip.stopped &&
                (d.contact && !d.contact.placeholder ? (
                  <Button
                    title={s.callAdmin}
                    variant="secondary"
                    onPress={() => void call(d.contact?.phone ?? '')}
                  />
                ) : (
                  <Hint>{s.noContact}</Hint>
                ))}
            </>
          )}
        </View>
      )}

      {rest.length > 0 && <Text style={styles.section}>{s.other}</Text>}
      {rest.map((x) => (
        <View key={x.run_id} style={styles.row}>
          <View style={styles.grow}>
            <Text style={styles.name}>{s.rowTitle(hhmm(x.meeting_at), x.venue_name)}</Text>
            <Text style={styles.small}>
              {s.people(x.stops.length)} · {x.step ? s.step[x.step] : s.planned}
              {x.by_admin ? ` · ${s.byAdmin}` : ''}
            </Text>
          </View>
          {x.step === null && (!trip || trip.step === null || trip.step === 'driving') && (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={s.startThis(x.label)}
              hitSlop={8}
              onPress={() =>
                Alert.alert(s.startThis(x.label), trip?.step === 'driving' ? s.startCloses : '', [
                  { text: t.common.cancel, style: 'cancel' },
                  { text: s.head, onPress: () => void head(x) },
                ])
              }
            >
              <Text style={styles.link}>{s.headShort}</Text>
            </Pressable>
          )}
        </View>
      ))}
      {gate && (
        <GpsGate
          state={gate.state}
          onClose={() => setGate(null)}
          onRetry={(next) => {
            if (next === 'ok') {
              const x = gate.trip
              setGate(null)
              void head(x)
            } else setGate({ ...gate, state: next })
          }}
        />
      )}
      {stopping && trip && (
        <StopModal
          visible
          onClose={() => setStopping(false)}
          onSend={(reason) => {
            setStopping(false)
            press(trip.run_id, 'stop', { reason })
          }}
        />
      )}
    </ScrollScreen>
  )
}

const styles = StyleSheet.create({
  grow: { flex: 1 },
  banner: { backgroundColor: '#fff4ce', borderRadius: 10, padding: 12, gap: 8 },
  bannerText: { fontSize: 15, color: '#7a4d00' },
  changed: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 2,
    borderColor: colors.danger,
    padding: 16,
    gap: 10,
  },
  changedTitle: { fontSize: 18, fontWeight: '700', color: colors.danger },
  undo: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#e3edfc',
    borderRadius: 10,
    padding: 14,
  },
  card: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 16,
    gap: 10,
  },
  venue: { fontSize: 22, fontWeight: '700', color: colors.text },
  big: { fontSize: 30, fontWeight: '700', color: colors.text },
  timer: { fontSize: 24, fontWeight: '700', color: colors.text, fontVariant: ['tabular-nums'] },
  small: { fontSize: 14, color: colors.muted },
  name: { fontSize: 17, color: colors.text },
  link: { fontSize: 17, fontWeight: '600', color: colors.primary, paddingVertical: 4 },
  section: { fontSize: 18, fontWeight: '700', color: colors.text },
  person: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 6 },
  check: {
    width: 34,
    height: 34,
    borderRadius: 8,
    borderWidth: 2,
    borderColor: colors.muted,
    alignItems: 'center',
    justifyContent: 'center',
  },
  checkOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  checkMark: { color: '#fff', fontSize: 20, fontWeight: '700' },
  gis: {
    minHeight: 46,
    paddingHorizontal: 16,
    borderRadius: 10,
    justifyContent: 'center',
    backgroundColor: '#e3edfc',
  },
  gisText: { fontSize: 16, fontWeight: '700', color: colors.primary },
  spare: { alignSelf: 'center', paddingVertical: 10, paddingHorizontal: 12 },
  spareText: { fontSize: 15, color: colors.muted, textDecorationLine: 'underline' },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    backgroundColor: colors.surface,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
  },
})
