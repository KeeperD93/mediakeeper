/**
 * PortalLists.vue — tab switching loads the tab it switches to.
 *
 * This file mounts the REAL TabStrip and clicks its buttons. The sibling
 * admin-tab test stubs the strip and assigns `activeTab` by hand, which
 * bypasses the event path entirely — the public tab shipped empty because
 * nothing exercised a real click.
 *
 * With `v-model` on the strip, Vue merges its own assignment handler ahead
 * of `switchTab`, so the "already on this tab" guard matched and returned
 * before fetching: the public feed was never requested.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'

const profileRef = ref({ role: 'user' })
const listsRef = ref([])
const publicListsRef = ref([])
const fetchMyLists = vi.fn()
const fetchPublicLists = vi.fn()

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: key => key }),
}))

vi.mock('@/composables/useApi', () => ({
  resolveScopedError: (_scope, _code, fallbackKey) => fallbackKey,
}))

vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: profileRef }),
}))

vi.mock('@/composables/portal/usePortalLists', () => ({
  usePortalLists: () => ({
    lists: listsRef,
    publicLists: publicListsRef,
    publicTotal: ref(0),
    publicHasMore: ref(false),
    publicCursor: ref(null),
    fetchMyLists,
    fetchPublicLists,
    fetchList: vi.fn(),
    createList: vi.fn(),
    updateList: vi.fn(),
    deleteList: vi.fn(),
    copyList: vi.fn(),
    removeItems: vi.fn(),
    removeContributor: vi.fn(),
    exportUrl: vi.fn(() => '#'),
  }),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ showToast: vi.fn() }),
}))

vi.mock('@/composables/useConfirm', () => ({
  useConfirm: () => vi.fn(() => Promise.resolve(true)),
}))

vi.mock('@/components/portal/lists/AdminListsTab.vue', () => ({
  default: { name: 'AdminListsTab', template: '<div class="adm-lists-stub" />' },
}))

vi.mock('@/components/portal/follows/FollowedTitles.vue', () => ({
  default: {
    name: 'FollowedTitles',
    props: ['mediaType'],
    template: '<div class="followed-stub">{{ mediaType }}</div>',
  },
}))

vi.mock('@/components/portal/lists/ListFormModal.vue', () => ({
  default: { name: 'ListFormModal', template: '<div />' },
}))

vi.mock('@/components/portal/lists/ListRow.vue', () => ({
  default: { name: 'ListRow', props: ['lst'], template: '<div class="list-row-stub" />' },
}))

vi.mock('@/components/portal/lists/ListExpansion.vue', () => ({
  default: { name: 'ListExpansion', template: '<div />' },
}))

vi.mock('@/components/common/MkSpinner.vue', () => ({
  default: { name: 'MkSpinner', template: '<div class="spinner-stub" />' },
}))

vi.mock('@/assets/styles/portal/admin-rich-row-header.css', () => ({}))
vi.mock('@/assets/styles/portal/admin-rich-row.css', () => ({}))
vi.mock('@/assets/styles/portal/admin-rich-row-info.css', () => ({}))
vi.mock('@/assets/styles/portal/admin-rich-row-actions.css', () => ({}))

import PortalLists from '@/views/portal/PortalLists.vue'

const PUBLIC_LIST = { id: 12345, name: 'Test Movie night', privacy: 'public_readonly' }

async function mountPage({ role = 'user' } = {}) {
  profileRef.value = { role }
  const wrapper = mount(PortalLists)
  await flushPromises()
  return wrapper
}

function tabButton(wrapper, label) {
  return wrapper.findAll('button.mk-tab').find(btn => btn.text().includes(label))
}

describe('PortalLists.vue — switching tabs', () => {
  beforeEach(() => {
    listsRef.value = []
    publicListsRef.value = []
    fetchMyLists.mockReset()
    fetchMyLists.mockResolvedValue([])
    fetchPublicLists.mockReset()
    fetchPublicLists.mockResolvedValue({ items: [] })
  })

  it('loads my own lists on mount', async () => {
    await mountPage()
    expect(fetchMyLists).toHaveBeenCalledTimes(1)
    expect(fetchPublicLists).not.toHaveBeenCalled()
  })

  it('fetches the public feed when the public tab is clicked', async () => {
    const wrapper = await mountPage()

    await tabButton(wrapper, 'portal.lists.tabPublic').trigger('click')
    await flushPromises()

    expect(fetchPublicLists).toHaveBeenCalledTimes(1)
    expect(fetchPublicLists).toHaveBeenCalledWith({ limit: 50 })
    expect(wrapper.vm.activeTab).toBe('public')
  })

  it('renders the public lists the feed returned', async () => {
    fetchPublicLists.mockImplementation(() => {
      publicListsRef.value = [PUBLIC_LIST]
      return Promise.resolve({ items: [PUBLIC_LIST] })
    })
    const wrapper = await mountPage()

    await tabButton(wrapper, 'portal.lists.tabPublic').trigger('click')
    await flushPromises()

    expect(wrapper.findAll('.list-row-stub')).toHaveLength(1)
    expect(wrapper.find('.arr-empty').exists()).toBe(false)
  })

  it('reloads my lists when coming back from the public tab', async () => {
    const wrapper = await mountPage()

    await tabButton(wrapper, 'portal.lists.tabPublic').trigger('click')
    await flushPromises()
    await tabButton(wrapper, 'portal.lists.tabMine').trigger('click')
    await flushPromises()

    expect(fetchMyLists).toHaveBeenCalledTimes(2)
    expect(wrapper.vm.activeTab).toBe('mine')
  })

  it('ignores a click on the tab already shown', async () => {
    const wrapper = await mountPage()

    await tabButton(wrapper, 'portal.lists.tabMine').trigger('click')
    await flushPromises()

    expect(fetchMyLists).toHaveBeenCalledTimes(1)
  })

  it('leaves the followed series to load on their own', async () => {
    const wrapper = await mountPage()

    await tabButton(wrapper, 'portal.lists.tabFollowed').trigger('click')
    await flushPromises()

    expect(wrapper.find('.followed-stub').text()).toBe('tv')
    expect(wrapper.find('.arr-empty').exists()).toBe(false)
    expect(fetchPublicLists).not.toHaveBeenCalled()
    expect(fetchMyLists).toHaveBeenCalledTimes(1)
  })

  it('mounts the admin tab without asking the server for lists', async () => {
    const wrapper = await mountPage({ role: 'admin' })

    await tabButton(wrapper, 'portal.lists.tabAdmin').trigger('click')
    await flushPromises()

    expect(wrapper.find('.adm-lists-stub').exists()).toBe(true)
    expect(fetchPublicLists).not.toHaveBeenCalled()
    expect(fetchMyLists).toHaveBeenCalledTimes(1)
  })
})
