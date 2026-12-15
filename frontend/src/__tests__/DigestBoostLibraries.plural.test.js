/**
 * The libraries of a running XP boost, read with the real texts: one library in the
 * singular, two in the plural, in French and in English.
 */
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

import DigestBoostRow from '@/components/portal/daily-digest/DigestBoostRow.vue'
import { boostView } from '@/utils/portal/dailyDigest'

const BOOST = {
  id: 1,
  name: 'Christmas Boost',
  description: '',
  multiplier: 2,
  ends_at: '2027-01-03T23:00:00+00:00',
  ends_local: '2027-01-03T23:59:00',
  actions: [],
}

function readLibrariesIn(locale, libraries) {
  const i18n = createI18n({ legacy: false, locale, fallbackLocale: 'en', messages: { en, fr } })
  const wrapper = mount(DigestBoostRow, {
    props: { boost: boostView({ ...BOOST, libraries }), open: true },
    global: { plugins: [i18n], stubs: { ChevronDown: true } },
  })
  return wrapper.findAll('.dd-more-body p').map(p => p.text())
}

describe('a boost names the libraries it counts', () => {
  it.each([
    ['fr', ['Noël'], 'Dans la bibliothèque Noël'],
    ['fr', ['Noël', 'Films'], 'Dans les bibliothèques Noël et Films'],
    ['en', ['Christmas'], 'In the Christmas library'],
    ['en', ['Christmas', 'Films'], 'In the Christmas and Films libraries'],
  ])('reads it in %s, as "%s"', (locale, libraries, expected) => {
    expect(readLibrariesIn(locale, libraries)[0]).toBe(expected)
  })

  it('says nothing when every library counts', () => {
    expect(readLibrariesIn('fr', [])[0]).not.toContain('bibliothèque')
  })
})
