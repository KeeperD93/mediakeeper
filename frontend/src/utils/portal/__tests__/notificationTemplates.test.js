/**
 * Every situation the bell knows, read with the texts it really ships: a type
 * without its line would show its raw slug, a misnamed field a blank.
 */
import { describe, it, expect } from 'vitest'
import { Bell } from 'lucide-vue-next'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'
import {
  iconComponentForNotification,
  labelForNotification,
} from '@/utils/portal/notificationLabel'

const read = (locale, type, payload) => {
  const { t } = createI18n({ legacy: false, locale, messages: { fr, en } }).global
  return labelForNotification({ type, payload }, t)
}

describe('the lines of the bell', () => {
  it.each([
    ['new_device_sign_in', { device: 'Firefox · Linux' }, 'Firefox · Linux'],
    ['new_device_sign_in', { device: null }, 'non reconnu'],
    ['sign_in_refused', {}, 'refusées'],
    ['password_changed', {}, 'mot de passe'],
    ['display_name_reset', {}, 'pseudo'],
    ['access_ending', { ends_at: '2026-01-31T12:00:00Z', days_left: 7 }, '2026'],
    ['maintenance_started', {}, 'maintenance'],
    ['news_published', { title: 'Test news' }, 'Test news'],
    ['news_published', { count: 12 }, '12'],
    ['portal_version_released', { version: '1.2.3' }, '1.2.3'],
    ['poll_opened', { title: 'Which movie?' }, 'Which movie?'],
    ['poll_reminder', { title: 'Which movie?' }, 'attend votre réponse : "Which movie?"'],
    ['poll_result', { title: 'Which movie?' }, 'Which movie?'],
    ['chat_mention', { from: 'Alice' }, 'Alice'],
    ['report_handled', { title: 'Test report' }, 'Test report'],
    ['report_handled', {}, 'message du chat'],
    ['new_request', { title: 'Test Movie' }, 'Test Movie'],
    ['ticket_answered', { ticket_id: 9, title: 'Test Movie' }, 'Test Movie'],
    ['duplicate_found', { count: 1, title: 'Test Movie' }, 'Test Movie'],
    ['duplicate_found', { count: 12, title: '' }, '12'],
    ['health_problem', { count: 1, title: 'Test Show' }, 'Test Show'],
    ['health_problem', { count: 12, title: '' }, '12'],
    ['account_expired', { user_id: 3, name: 'Alice' }, 'Alice'],
  ])('%s reads in both languages, with its own icon', (type, payload, words) => {
    const line = read('fr', type, payload)

    expect(line).toContain(words)
    expect(line).not.toMatch(/[{}]|portal\.|Invalid/)
    expect(read('en', type, payload)).not.toBe(line)
    expect(iconComponentForNotification(type)).not.toBe(Bell)
  })

  it.each(['ticket_created', 'ticket_answered', 'ticket_replied', 'ticket_resolved'])(
    '%s calls it an issue, as the screens do',
    type => {
      const payload = { ticket_id: 9, title: 'Test Movie' }

      expect(read('fr', type, payload)).toMatch(/problème.*"Test Movie"/)
      expect(read('en', type, payload)).toMatch(/issue.*"Test Movie"/)
    },
  )
})
