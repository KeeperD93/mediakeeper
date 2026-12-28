/** The save bar of the settings: there from the first change on, gone once nothing is to be saved. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { computed, nextTick, reactive, ref } from 'vue'

const h = vi.hoisted(() => ({ settings: null }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ hash: '#identity' }),
  useRouter: () => ({ replace: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalSettings', () => ({ usePortalSettings: () => h.settings }))
vi.mock('@/composables/portal/usePortalAuth', async () => {
  const vue = await import('vue')
  return {
    usePortalAuth: () => ({ profile: vue.ref({}), gdpr: vue.ref({}), replaceProfile: vi.fn() }),
  }
})
vi.mock('@/composables/portal/useProfileData', async () => {
  const vue = await import('vue')
  return {
    useProfileData: () => ({
      loading: vue.ref(false),
      stats: vue.ref({}),
      ranking: vue.ref({}),
      titleKey: vue.ref(''),
      rankTier: vue.ref('gold'),
      trophies: vue.ref([]),
      load: async () => {},
    }),
  }
})
vi.mock('@/composables/useApi', async original => ({
  ...(await original()),
  useApi: () => ({ apiGet: async () => null }),
}))

import i18n from '@/i18n'
import PortalSettings from '@/views/portal/PortalSettings.vue'

const said = key => i18n.global.t(`portal.settings.save.${key}`)
let page

function settings() {
  const form = reactive({ bio: '', display_name: 'Alice' })
  const saved = ref('')
  const lastSaveError = ref(null)
  return {
    form,
    dirty: computed(() => form.bio !== saved.value),
    saving: ref(false),
    lastSaveError,
    usernameState: reactive({}),
    usernameCheck: reactive({ pending: false }),
    fetchUsernameState: async () => {},
    checkUsername: vi.fn(),
    refuseUsername: vi.fn(),
    discard: () => (form.bio = saved.value),
    save: async () => {
      if (form.bio === 'refused') {
        lastSaveError.value = 'unknown'
        return { ok: false, error: 'unknown' }
      }
      saved.value = form.bio
      return { ok: true }
    },
  }
}

const bar = () => page.find('.pt-settings-savebar')
const write = async text => {
  h.settings.form.bio = text
  await nextTick()
}

beforeEach(async () => {
  h.settings = settings()
  page = mount(PortalSettings, {
    attachTo: document.body,
    global: {
      plugins: [i18n],
      stubs: {
        SettingsHero: true,
        SettingsTabIdentity: { template: '<input class="field" />' },
      },
    },
  })
  await flushPromises()
})
afterEach(() => page.unmount())

describe('The save bar of the portal settings', () => {
  it('is not there while nothing changed', () => {
    expect(page.find('.pt-settings-tabs').exists()).toBe(true)
    expect(bar().exists()).toBe(false)
  })

  it('comes with the first change, and leaves once it is undone', async () => {
    await write('A few words')
    expect(bar().text()).toContain(said('dirty'))

    await bar().findAll('button')[0].trigger('click')
    await flushPromises()
    expect(bar().exists()).toBe(false)
  })

  it('does not wait for its glow, which never ends, to leave', () => {
    // Without the type, Vue keeps it 2.4 s, out of sight, over what it covered.
    expect(page.find('[name="pt-settings-savebar"]').attributes('type')).toBe('transition')
  })

  it('leaves once saved, and stays with the reason when it was refused', async () => {
    await write('refused')
    await bar().findAll('button')[1].trigger('click')
    await flushPromises()
    expect(bar().text()).toContain(said('error'))

    await write('A few words')
    await bar().findAll('button')[1].trigger('click')
    await flushPromises()
    expect(bar().exists()).toBe(false)
  })

  it('brings back in sight the field being filled, and nothing else', async () => {
    const field = page.find('.field').element
    field.scrollIntoView = vi.fn()

    await write('A few words')
    await flushPromises()
    expect(field.scrollIntoView).not.toHaveBeenCalled() // somebody else's change

    await write('')
    field.focus()
    await write('A few words')
    await flushPromises()
    expect(field.scrollIntoView).toHaveBeenCalledWith({ block: 'nearest' })
  })
})
