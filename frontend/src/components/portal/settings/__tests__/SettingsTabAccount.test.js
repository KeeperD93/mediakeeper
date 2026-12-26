/** The account tab names what the member signs in with, not the pseudo they show. */
import { expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import i18n from '@/i18n'
import SettingsTabAccount from '@/components/portal/settings/SettingsTabAccount.vue'

const row = profile => {
  const page = mount(SettingsTabAccount, {
    props: { profileData: profile },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  return page.find('.pt-settings-info-row').text()
}
const label = i18n.global.t('portal.settings.account.signInName')

it.each([
  [{ username: 'alice.emby', display_name: 'Captain' }, 'alice.emby'],
  [{ username: null, display_name: 'Captain' }, '—'],
])('%j', (profile, shown) => {
  expect(row(profile)).toBe(label + shown)
})
