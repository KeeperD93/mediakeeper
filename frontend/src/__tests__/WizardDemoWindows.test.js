/**
 * First-login wizard, « Aides » step: the windows drawn in the demos are copies made by hand.
 * Every title, field, choice, hint and button of the real window is in its drawing.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet: async () => ({}) }),
}))
vi.mock('@/composables/portal/useRooms', () => ({ useRooms: () => ({}) }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: { __v_isRef: true, value: null } }),
}))

import EventCreateModal from '@/components/portal/EventCreateModal.vue'
import RequestModal from '@/components/portal/RequestModal.vue'
import ListFormModal from '@/components/portal/lists/ListFormModal.vue'
import TicketCreateModal from '@/components/portal/tickets/TicketCreateModal.vue'
import DemoListFrames from '@/components/portal/wizard/help/DemoListFrames.vue'
import DemoNightFrames from '@/components/portal/wizard/help/DemoNightFrames.vue'
import DemoRequestFrames from '@/components/portal/wizard/help/DemoRequestFrames.vue'
import DemoTicketFrames from '@/components/portal/wizard/help/DemoTicketFrames.vue'

const mounted = []

async function open(component, props) {
  const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
  const wrapper = mount(component, {
    props,
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t },
      stubs: { EmbyMediaPicker: true },
    },
  })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

const texts = found => found.map(one => one.text()).filter(Boolean)
const asked = real =>
  texts(real.findAll('h2, label, button, [class$="-label"], [class$="-hint"], [class*="-label "]'))

/** What the real window says and its drawing does not. */
async function missing(real, demo) {
  const drawn = new Set(texts((await open(demo)).findAll('.wzh-pv-dialog *')))
  expect(asked(real).length).toBeGreaterThan(1)
  return asked(real).filter(text => !drawn.has(text))
}

afterEach(() => mounted.splice(0).forEach(one => one.unmount()))

describe('the windows drawn in the demos', () => {
  it('« Créer un événement », private with its guests, public with its seats', async () => {
    const real = await open(EventCreateModal)
    expect(asked(real)).toContain('Invités')
    expect(await missing(real, DemoNightFrames)).toEqual([])

    await real.findAll('[aria-pressed]')[1].trigger('click')
    expect(asked(real)).toContain('Nombre de places')
    expect(await missing(real, DemoNightFrames)).toEqual([])
  })

  it('« Créer une liste »', async () => {
    const real = await open(ListFormModal, { open: true })
    expect(await missing(real, DemoListFrames)).toEqual([])
  })

  it('« Signaler un problème »', async () => {
    expect(await missing(await open(TicketCreateModal), DemoTicketFrames)).toEqual([])
  })

  it('« Faire une demande », for a film', async () => {
    const item = { tmdb_id: 12345, media_type: 'movie', title: 'Test Movie', year: 2024 }
    expect(await missing(await open(RequestModal, { item }), DemoRequestFrames)).toEqual([])
  })
})
