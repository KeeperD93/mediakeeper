/** A click beside the help center closes it while reading, never while an article is written. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { ref } from 'vue'

const ARTICLE = { id: 4, title: 'Test article', body_html: '<p>Text</p>', category: 'general' }

vi.mock('@/composables/portal/usePortalHelp', () => ({
  usePortalHelp: () => ({
    HELP_CATEGORIES: ['general'],
    loading: ref(false),
    error: ref(null),
    lang: ref('fr'),
    search: ref(''),
    activeCategory: ref('general'),
    categoryCounts: ref({ general: 1 }),
    filteredArticles: ref([ARTICLE]),
    articlesInActiveCategory: ref([ARTICLE]),
    load: vi.fn(),
    selectCategory: vi.fn(),
  }),
}))
vi.mock('@/composables/portal/usePortalHelpAdmin', () => ({ usePortalHelpAdmin: () => ({}) }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ role: 'admin' }) }),
}))

import PortalHelpOverlay from '@/components/portal/PortalHelpOverlay.vue'
import { mountInFrench } from '@/__tests__/pollFixtures'

let wrapper
const isOpen = () => wrapper.find('.pt-help-overlay').exists()
const clickBeside = async () => {
  await wrapper.get('.pt-help-overlay').trigger('click')
  await flushPromises()
}

beforeEach(async () => {
  wrapper = mountInFrench(PortalHelpOverlay, { props: { open: true } })
  await flushPromises()
})
afterEach(() => wrapper.unmount())

describe('the help center', () => {
  it('closes on a click beside it while it is read', async () => {
    await clickBeside()
    expect(isOpen()).toBe(false)
  })

  it('stays open on a click beside it while an article is written, and its cross closes it', async () => {
    await wrapper.get('.pt-help-card-edit').trigger('click')
    expect(wrapper.find('.pt-help-edit').exists()).toBe(true)
    await clickBeside()
    expect(isOpen()).toBe(true)
    await wrapper.get('.pt-help-close').trigger('click')
    expect(isOpen()).toBe(false)
  })
})
