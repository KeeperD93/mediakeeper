/** The button of a title's page: follow a series, or wait for a film not out yet. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'
import { TOAST_TYPE } from '@/constants/toast'

const h = vi.hoisted(() => ({
  apiPost: vi.fn(),
  apiDelete: vi.fn(),
  showToast: vi.fn(),
  profile: { value: null },
}))

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: h.profile }),
}))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiPost: h.apiPost, apiDelete: h.apiDelete }),
  resolveScopedError: (scope, code, fallbackKey) => `error:${scope}.${code}|${fallbackKey}`,
}))

import FollowButton from '@/components/portal/detail/FollowButton.vue'

const SHOW = { tmdb_id: 501, media_type: 'tv', title: 'Test Show', followed: false }
const FILM = {
  tmdb_id: 601,
  media_type: 'movie',
  title: 'Test Movie',
  followed: false,
  to_come: true,
  release_day: '2027-03-10',
}

let wrapper

function mountButton(media, props = {}) {
  const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
  wrapper = mount(FollowButton, {
    props: { media, ...props },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  return wrapper
}

async function click() {
  await wrapper.find('button').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  h.profile.value = { hide_adult: true }
  h.apiPost.mockResolvedValue({ success: true })
  h.apiDelete.mockResolvedValue({ success: true })
})
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('FollowButton', () => {
  it('follows a series, then stops', async () => {
    mountButton(SHOW)
    expect(wrapper.text()).toBe('Suivre')

    await click()
    expect(h.apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/follows/series/501')
    expect(wrapper.text()).toBe('Série suivie')
    expect(wrapper.find('button').attributes('title')).toBe('Ne plus suivre')
    expect(h.showToast.mock.lastCall[1]).toBe(TOAST_TYPE.OK)

    await click()
    expect(h.apiDelete).toHaveBeenCalledExactlyOnceWith('/api/portal/follows/series/501')
    expect(wrapper.text()).toBe('Suivre')
  })

  it('waits for a film, and says until when', async () => {
    mountButton(FILM)
    expect(wrapper.text()).toBe('Me prévenir à la sortie')

    await click()

    expect(h.apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/follows/releases/601')
    expect(wrapper.text()).toBe('Rappel activé')
    expect(h.showToast.mock.lastCall[0]).toContain('10 mars 2027')
  })

  it('says nothing of a day nobody knows', async () => {
    mountButton({ ...FILM, release_day: null })
    await click()

    expect(h.showToast.mock.lastCall[0]).toContain('Test Movie')
    expect(h.showToast.mock.lastCall[0]).not.toMatch(/null|undefined|Invalid/)
  })

  it.each([
    ['a film already out', { ...FILM, to_come: false }, {}],
    ['a film already in the library', FILM, { inLibrary: true }],
    ['an adult title, for whoever hides them', { ...SHOW, is_adult: true }, {}],
  ])('is not offered on %s', (_case, media, props) => {
    expect(mountButton(media, props).find('button').exists()).toBe(false)
  })

  it.each([
    ['a film that landed meanwhile', { ...FILM, followed: true, to_come: false }, true],
    ['a title marked as adult meanwhile', { ...SHOW, followed: true, is_adult: true }, false],
  ])('lets go of %s', async (_case, media, inLibrary) => {
    mountButton(media, { inLibrary })
    await click()

    expect(h.apiDelete).toHaveBeenCalledOnce()
  })

  it('offers an adult title to whoever shows them', () => {
    h.profile.value = { hide_adult: false }
    expect(mountButton({ ...SHOW, is_adult: true }).text()).toBe('Suivre')
  })

  it('keeps showing what the server kept when it refuses', async () => {
    h.apiPost.mockRejectedValue(new Error('too_many_series'))
    mountButton(SHOW)
    await click()

    expect(wrapper.text()).toBe('Suivre')
    expect(h.showToast).toHaveBeenCalledExactlyOnceWith(
      'error:portal.follows.errors.too_many_series|portal.follows.errors.failed',
      TOAST_TYPE.ERR,
    )
  })

  it('promises nothing to a member who turned these notifications off', async () => {
    h.apiPost.mockResolvedValue({ success: true, muted: true })
    mountButton(SHOW)
    await click()

    expect(wrapper.text()).toBe('Série suivie')
    const [said, type] = h.showToast.mock.lastCall
    expect(said).toContain('vous avez coupé ces notifications')
    expect(type).toBe(TOAST_TYPE.WARN)
  })

  it('sends a double click once', async () => {
    let answer
    h.apiPost.mockReturnValue(new Promise(resolve => (answer = resolve)))
    mountButton(SHOW)
    await wrapper.find('button').trigger('click')
    await wrapper.find('button').trigger('click')
    answer({ success: true })
    await flushPromises()

    expect(h.apiPost).toHaveBeenCalledOnce()
    expect(h.apiDelete).not.toHaveBeenCalled()
  })

  it('has its own words for each refusal of the server', () => {
    mountButton(SHOW)
    const codes = [
      'adult_content_hidden',
      'already_available',
      'already_released',
      'title_unavailable',
      'too_many_reminders',
      'too_many_series',
    ]
    for (const words of [fr, en]) {
      expect(Object.keys(words.portal.follows.errors).sort()).toEqual([...codes, 'failed'].sort())
    }
  })
})
