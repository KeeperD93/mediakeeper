/**
 * Identity tab of the settings: the flag next to the username says the verdict of the
 * live check, refusals included (too short, invalid characters), and nothing otherwise.
 */
import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

import SettingsTabIdentity from '../SettingsTabIdentity.vue'
import { DISPLAY_NAME_FLAGS, DISPLAY_NAME_REASON } from '@/constants/displayName'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ locale: ref('fr'), t: key => key }),
}))

const tabWith = (usernameCheck, usernameState = {}) =>
  mount(SettingsTabIdentity, {
    props: {
      form: { display_name: 'Alice', bio: '' },
      profileData: { avatar_url: null, avatar_is_custom: false },
      usernameState: { lock_days: 180, ...usernameState },
      usernameCheck: { suggestions: [], ...usernameCheck },
      uploadAvatar: vi.fn(),
      deleteCustomAvatar: vi.fn(),
      checkUsername: vi.fn(),
    },
  })
const flagFor = usernameCheck => tabWith(usernameCheck).find('.pt-settings-uname-flag')

describe('SettingsTabIdentity.vue, username flag', () => {
  it.each([
    ['current', 'warn', 'usernameCurrent'],
    ['free', 'ok', 'usernameAvailable'],
    ['taken', 'err', 'usernameTaken'],
    ['reserved', 'err', 'usernameReserved'],
    ['too_short', 'err', 'usernameTooShort'],
    ['mixed_scripts', 'err', 'usernameMixedScripts'],
    ['invalid', 'err', 'usernameInvalid'],
    ['locked', 'err', 'usernameLockedShort'],
    ['generated', 'err', 'usernameGenerated'],
    ['previous', 'err', 'usernamePrevious'],
  ])('says « %s » with its tone', (reason, tone, key) => {
    const flag = flagFor({ reason })
    expect(flag.classes()).toContain(`pt-settings-uname-flag--${tone}`)
    expect(flag.text()).toBe(`portal.settings.identity.${key}`)
  })

  it.each(Object.entries({ fr, en }))(
    'has a text for every verdict, here and in the wizard (%s)',
    (_, texts) => {
      for (const reason of Object.values(DISPLAY_NAME_REASON)) {
        const key = DISPLAY_NAME_FLAGS[reason].key.split('.').pop()
        expect(texts.portal.settings.identity[key], key).toBeTruthy()
        expect(texts.portal.wizard.name.reason[reason], reason).toBeTruthy()
      }
    },
  )

  it('says it is checking while the check runs', () => {
    expect(flagFor({ reason: null, pending: true }).text()).toBe(
      'portal.settings.forceUsername.checking',
    )
  })

  it('shows nothing for no verdict or a failed check', () => {
    expect(flagFor({ reason: null }).exists()).toBe(false)
    expect(flagFor({ reason: 'error' }).exists()).toBe(false)
  })
})

describe('SettingsTabIdentity.vue, a username that is the sign-in name', () => {
  const EXPOSED = { reason: 'free', exposesSignInName: true }
  /** What a screen reader says with the field, and out loud as soon as it changes. */
  const spoken = wrapper => {
    const ids = wrapper.get('#pt-set-username').attributes('aria-describedby').split(' ')
    const parts = ids.map(id => wrapper.get(`[id="${id}"]`))
    return {
      withField: parts.map(part => part.text()).join(' '),
      atOnce: parts.filter(part => part.attributes('aria-live') === 'polite').map(p => p.text()),
    }
  }

  it('warns under the field, in a place read out as soon as it fills', () => {
    const key = 'portal.settings.identity.usernameSignInName'
    expect(spoken(tabWith(EXPOSED)).atOnce).toEqual([key])
    expect(spoken(tabWith(EXPOSED)).withField).toContain(key)
    expect(spoken(tabWith({ reason: 'free', exposesSignInName: false })).atOnce).toEqual([''])
  })

  it('is brought to the screen while the name is typed, never when the page opens', async () => {
    const scrollIntoView = (Element.prototype.scrollIntoView = vi.fn())
    const wrapper = tabWith({ reason: null })
    document.body.append(wrapper.element)
    await wrapper.setProps({ usernameCheck: { suggestions: [], ...EXPOSED } })
    expect(scrollIntoView).not.toHaveBeenCalled()

    wrapper.get('#pt-set-username').element.focus()
    await wrapper.setProps({ usernameCheck: { suggestions: [], reason: null } })
    await wrapper.setProps({ usernameCheck: { suggestions: [], ...EXPOSED } })
    expect(scrollIntoView).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('says nothing on a name nobody can change yet', () => {
    expect(spoken(tabWith(EXPOSED, { locked: true })).atOnce).toEqual([''])
  })
})
