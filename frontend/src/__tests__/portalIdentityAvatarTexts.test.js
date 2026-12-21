/**
 * Portal settings > Identity — the note that says a chosen image is already saved.
 * Pinned in both languages: it is the whole point of the change, and nothing else
 * would catch a text that goes missing.
 */
import { describe, it, expect, afterEach } from 'vitest'
import i18n from '@/i18n'

const initial = i18n.global.locale.value
const KEY = 'portal.settings.identity.avatarSavedNow'

afterEach(() => {
  i18n.global.locale.value = initial
})

describe('Identity tab — the immediate-save note', () => {
  it.each([
    ['fr', 'Enregistrer'],
    ['en', 'Save'],
  ])('%s: names the save button it does not apply to', (locale, button) => {
    i18n.global.locale.value = locale
    const text = i18n.global.t(KEY)
    expect(text).toContain(button)
    expect(text.length).toBeGreaterThan(40)
  })
})
