import { describe, expect, it } from 'vitest'
import { actionLabel, describePayload } from './actionLabels'

describe('audit labels', () => {
  it('translates known actions and keeps unknown ones', () => {
    expect(actionLabel('user.deactivated')).toBe('Пользователь деактивирован')
    expect(actionLabel('trip.started')).toBe('trip.started')
  })

  it('describes changes and plain fields', () => {
    expect(
      describePayload({ changes: { full_name: ['Старое', 'Новое'] }, via: 'cli' }),
    ).toBe('имя: Старое → Новое; через: cli')
  })
})
