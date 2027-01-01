/** Identity tab of the settings: a refused photo says the real reason. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import i18n from '@/i18n'

const showToast = vi.fn()
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

import { RATE_LIMITED_NOTIFIED } from '@/composables/apiClient'
import { AVATAR_MAX_BYTES } from '@/constants/portalOnboarding'
import SettingsTabIdentity from '../SettingsTabIdentity.vue'

const initial = i18n.global.locale.value
beforeEach(() => {
  showToast.mockReset()
  i18n.global.locale.value = 'fr'
})
afterEach(() => {
  i18n.global.locale.value = initial
})

async function toastFor(code, { size = 1, uploadAvatar } = {}) {
  const wrapper = mount(SettingsTabIdentity, {
    global: { plugins: [i18n] },
    props: {
      form: { display_name: 'Alice', bio: '' },
      usernameCheck: { suggestions: [] },
      uploadAvatar: uploadAvatar ?? vi.fn().mockRejectedValue(new Error(code)),
      deleteCustomAvatar: vi.fn(),
      checkUsername: vi.fn(),
    },
  })
  const input = wrapper.find('input[type="file"]')
  const photo = Object.defineProperty(new File(['x'], 'photo.png'), 'size', { value: size })
  Object.defineProperty(input.element, 'files', { value: [photo] })
  await input.trigger('change')
  await flushPromises()
  expect(showToast).toHaveBeenCalledTimes(1)
  return showToast.mock.calls[0]
}

describe('SettingsTabIdentity.vue, refused photo', () => {
  it.each([
    ['avatar_too_large', 'Image trop grande (5 Mo maximum).'],
    ['http_413', 'trop lourde pour être envoyée'],
    ['avatar_extension_not_allowed', 'Format non supporté'],
    ['avatar_mime_not_allowed', 'Format non supporté'],
    ['avatar_invalid_image', "n'est pas l'image que son nom annonce"],
    ['avatar_empty', 'Ce fichier est vide'],
    ['avatar_write_failed', "Impossible d'enregistrer"],
    ['http_502', "Impossible d'enregistrer"],
  ])('%s', async (code, words) => {
    const [text, type] = await toastFor(code)
    expect(text).toContain(words)
    expect(type).toBe('err')
  })

  it('says the size allowed for a photo past it, without sending it', async () => {
    const uploadAvatar = vi.fn()
    const [text] = await toastFor(null, { size: AVATAR_MAX_BYTES + 1, uploadAvatar })
    expect(text).toBe('Image trop grande (5 Mo maximum).')
    expect(uploadAvatar).not.toHaveBeenCalled()
  })

  it('adds nothing to the toast of a rate limit', async () => {
    expect((await toastFor(RATE_LIMITED_NOTIFIED))[0]).toBe('')
  })
})
