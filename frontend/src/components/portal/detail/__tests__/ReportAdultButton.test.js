/**
 * "Report as adult" on a title's page: nothing leaves without an agreement, the
 * page then says what became of the report, and an admin's one applies at once.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'
import { TOAST_TYPE } from '@/constants/toast'

const h = vi.hoisted(() => ({
  apiPost: vi.fn(),
  confirm: vi.fn(),
  showToast: vi.fn(),
  profile: { value: null },
}))

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => h.confirm }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: h.profile }),
}))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiPost: h.apiPost }),
  resolveScopedError: (scope, code, fallbackKey) => `error:${scope}.${code}|${fallbackKey}`,
}))

import ReportAdultButton from '@/components/portal/detail/ReportAdultButton.vue'

const FILM = { tmdb_id: 12345, media_type: 'movie', title: 'Test Movie', adult_reported: false }

let wrapper

function mountButton(props = {}) {
  const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
  wrapper = mount(ReportAdultButton, {
    props: { media: FILM, ...props },
    global: { plugins: [i18n] },
    attachTo: document.body,
  })
  return wrapper
}

async function click() {
  await wrapper.find('button').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  h.profile.value = { role: 'user', has_backoffice_access: false }
  h.confirm.mockResolvedValue(true)
  h.apiPost.mockResolvedValue({ status: 'received' })
})
afterEach(() => wrapper.unmount())

describe('ReportAdultButton — a member', () => {
  it('asks first, sends which title and nothing else, then says it waits', async () => {
    mountButton()
    expect(wrapper.text()).toBe('Signaler comme adulte')

    await click()

    const asked = h.confirm.mock.calls[0][0]
    expect(asked.message).toContain('Test Movie')
    expect(asked.message).toContain("L'administrateur vérifiera")
    expect(asked.confirmLabel).toBe('Signaler')
    expect(h.apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/catalog/adult-report', {
      tmdb_id: 12345,
      media_type: 'movie',
    })
    expect(h.showToast.mock.calls[0][1]).toBe(TOAST_TYPE.OK)
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.text()).toBe('Signalé, en attente de vérification')
    expect(document.activeElement).toBe(wrapper.element)
    expect(wrapper.emitted('confirmed')).toBeUndefined()
  })

  it('sends nothing when they change their mind', async () => {
    h.confirm.mockResolvedValue(false)
    mountButton()
    await click()

    expect(h.apiPost).not.toHaveBeenCalled()
    expect(wrapper.find('button').element.disabled).toBe(false)
  })

  it('says a title was already reviewed', async () => {
    h.apiPost.mockResolvedValue({ status: 'already_reviewed' })
    mountButton()
    await click()

    expect(h.showToast.mock.calls[0][1]).toBe(TOAST_TYPE.INFO)
    expect(wrapper.text()).toBe("Déjà vérifié par l'administrateur")
  })

  it('remembers their own report when they come back to the page', () => {
    mountButton({ media: { ...FILM, adult_reported: true } })

    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.text()).toBe('Signalé, en attente de vérification')
  })

  it.each(['too_many_pending_reports', 'title_unavailable', 'http_500'])(
    'says why on %s and can be tried again',
    async code => {
      vi.spyOn(console, 'error').mockImplementation(() => {})
      h.apiPost.mockRejectedValue(new Error(code))
      mountButton()
      await click()

      expect(h.showToast).toHaveBeenCalledExactlyOnceWith(
        `error:portal.detail.adultReport.errors.${code}|portal.detail.adultReport.errors.failed`,
        TOAST_TYPE.ERR,
      )
      expect(wrapper.find('button').element.disabled).toBe(false)
      expect(document.activeElement).toBe(wrapper.find('button').element)
    },
  )

  it('cannot be sent twice while the first one is on its way', async () => {
    let finish
    h.apiPost.mockImplementation(() => new Promise(resolve => (finish = resolve)))
    mountButton()
    await click()

    expect(wrapper.find('button').element.disabled).toBe(true)
    finish({ status: 'received' })
    await flushPromises()
    expect(h.apiPost).toHaveBeenCalledTimes(1)
  })
})

describe('ReportAdultButton — a title already known as adult', () => {
  it('has nothing to offer', () => {
    mountButton({ media: { ...FILM, is_adult: true } })

    expect(wrapper.text()).toBe('')
  })
})

describe('ReportAdultButton — an admin', () => {
  it.each([
    [true, 'Vous pourrez revenir en arrière'],
    [false, "Seul un administrateur qui a accès à l'espace d'administration"],
  ])('is told it applies at once and who can undo it (admin area: %s)', async (access, undo) => {
    h.profile.value = { role: 'admin', has_backoffice_access: access }
    h.apiPost.mockResolvedValue({ status: 'confirmed' })
    mountButton()
    await click()

    const asked = h.confirm.mock.calls[0][0]
    expect(asked.message).toContain('tout de suite')
    expect(asked.message).toContain(undo)
    expect(asked.confirmLabel).toBe('Cacher le titre')
    expect(wrapper.emitted('confirmed')).toHaveLength(1)
    await wrapper.setProps({ media: { ...FILM, is_adult: true } }) // what the page does
    expect(wrapper.text()).toBe('Caché à ceux qui masquent les contenus adultes')
    expect(document.activeElement).toBe(wrapper.element)
  })

  it('without the admin area, is told a title was already reviewed', async () => {
    h.profile.value = { role: 'admin', has_backoffice_access: false }
    h.apiPost.mockResolvedValue({ status: 'already_reviewed' })
    mountButton()
    await click()

    expect(wrapper.text()).toBe("Déjà vérifié par l'administrateur")
    expect(wrapper.emitted('confirmed')).toBeUndefined()
  })
})
