import { afterEach, describe, it, expect } from 'vitest'
import i18n from '@/i18n'
import { chatAuthorName } from '@/utils/portal/chatAuthor'

const initial = i18n.global.locale.value
afterEach(() => (i18n.global.locale.value = initial))

describe('chatAuthorName', () => {
  const provisional = {
    user_id: 2,
    user_name: 'Renard-Bleu-42',
    user_names: { fr: 'Renard-Bleu-42', en: 'Blue-Fox-42' },
  }

  it.each([
    ['fr', 'Renard-Bleu-42'],
    ['en', 'Blue-Fox-42'],
  ])('gives a provisional pseudo in the language of the reader (%s)', (locale, name) => {
    i18n.global.locale.value = locale
    expect(chatAuthorName(provisional)).toBe(name)
  })

  it('keeps the name given in a language the pseudo does not come in', () => {
    i18n.global.locale.value = 'de'
    expect(chatAuthorName(provisional)).toBe('Renard-Bleu-42')
  })

  it('shows a chosen name, and one from a server not updated yet, as they are', () => {
    i18n.global.locale.value = 'en'
    expect(chatAuthorName({ user_id: 2, user_name: 'Alice', user_names: null })).toBe('Alice')
    expect(chatAuthorName({ user_id: 2, user_name: 'Alice' })).toBe('Alice')
    expect(chatAuthorName({ user_id: 2, user_name: null })).toBe('#2')
  })
})
