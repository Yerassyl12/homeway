import { File } from 'expo-file-system'
import { api, apiUpload } from '../../api/client'
import type { Answer } from './logic'
import type { Contact, Press, Shift } from './types'

export const myShift = (date: string) => api<Shift>(`/me/shift/${date}`)

export const sendEvents = (events: Press[], sentAt: string) =>
  api<Answer[]>('/me/trip-events', {
    method: 'POST',
    body: {
      sent_at: sentAt,
      events: events.map(({ id, run_id, kind, at, came, reason }) => ({
        id,
        run_id,
        kind,
        at,
        came,
        reason,
      })),
    },
  })

export const uploadPhoto = (runId: string, uri: string) =>
  apiUpload(`/me/runs/${runId}/photo`, 'photo', new File(uri))

export const ackPlan = (shift_date: string, plan_id: string) =>
  api<void>('/me/plan-acks', { method: 'POST', body: { shift_date, plan_id } })

export const getContact = () => api<Contact>('/company/contact')
