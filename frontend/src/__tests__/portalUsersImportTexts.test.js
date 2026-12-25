/**
 * Portal users → Emby import and sync: the message at the end of each, rendered by the
 * real translations in French and English. Every count must reach the screen — a
 * placeholder the page does not fill would read as "{taken}" to the admin.
 */
import { describe, it, expect, afterEach } from 'vitest'
import i18n from '@/i18n'

const initial = i18n.global.locale.value

afterEach(() => {
  i18n.global.locale.value = initial
})

describe('Emby import result texts', () => {
  it.each([
    ['fr', '2 utilisateur(s) importé(s), 1 ignoré(s) : un membre porte déjà ce nom'],
    ['en', '2 user(s) imported, 1 skipped: a member already has that name'],
  ])('%s: the imported and skipped counts are both filled in', (locale, expected) => {
    i18n.global.locale.value = locale
    expect(
      i18n.global.t('requestsAdmin.users.toasts.importedNameTaken', { created: 2, taken: 1 }),
    ).toBe(expected)
  })
})

// A picture or an email brought up to date counts too: "linked" would claim a link nobody made.
describe('Emby sync result texts', () => {
  it.each([
    ['fr', '2 compte(s) mis à jour, 3 déjà à jour, 1 non trouvés, 4 email(s) récupéré(s)'],
    ['en', '2 account(s) updated, 3 already up-to-date, 1 unmatched, 4 email(s) retrieved'],
  ])('%s: says how many accounts changed, not that they were linked', (locale, expected) => {
    i18n.global.locale.value = locale
    expect(
      i18n.global.t('requestsAdmin.users.toasts.embyIdsSynced', {
        updated: 2,
        already: 3,
        unmatched: 1,
        emails: 4,
      }),
    ).toBe(expected)
  })
})
