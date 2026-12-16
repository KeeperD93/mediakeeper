/**
 * Pinning a news item from the admin screen: the form carries ``pinned`` both
 * ways, and the list flags a pinned item and names each type in the reader's
 * language instead of the raw stored value.
 */
import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

// Partial: ``src/i18n.js``, pulled in by ``utils/datetime``, needs createI18n.
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: (k, p) => (p ? `${k}:${JSON.stringify(p)}` : k) }),
}))

const fetchNews = vi.fn()
const news = ref([])

vi.mock('@/composables/portal/usePortalNews', () => ({
  usePortalNews: () => ({
    news,
    hasMore: ref(false),
    loading: ref(false),
    fetchNews,
    createNews: vi.fn(),
    updateNews: vi.fn(),
    deleteNews: vi.fn(),
  }),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ showToast: vi.fn() }),
}))

vi.mock('@/composables/useConfirm', () => ({
  useConfirm: () => vi.fn().mockResolvedValue(false),
}))

import AdminNews from '../AdminNews.vue'
import AdminNewsForm from '../AdminNewsForm.vue'

const article = (extra = {}) => ({
  id: 1,
  title: 'Test news',
  content: 'First paragraph.',
  image_url: null,
  type: 'announcement',
  pinned: false,
  start_at: null,
  end_at: null,
  created_at: '2026-11-12T10:00:00Z',
  ...extra,
})

const mountList = items => {
  news.value = items
  return mount(AdminNews, { global: { stubs: { PortalLoadMore: true } } })
}

describe('AdminNewsForm.vue — pin checkbox', () => {
  it('carries pinned false when the box is left alone', async () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })
    await wrapper.find('.pt-input').setValue('Test news')

    await wrapper.find('.pt-btn--primary').trigger('click')

    const [payload] = wrapper.emitted('submit')[0]
    expect(payload.pinned).toBe(false)
    wrapper.unmount()
  })

  it('carries pinned true once the box is ticked', async () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })
    await wrapper.find('.pt-input').setValue('Test news')
    await wrapper.find('.pt-check-row input[type="checkbox"]').setValue(true)

    await wrapper.find('.pt-btn--primary').trigger('click')

    const [payload] = wrapper.emitted('submit')[0]
    expect(payload.pinned).toBe(true)
    wrapper.unmount()
  })

  it('offers exactly the types the server validates', () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })

    const options = wrapper.findAll('option').map(o => o.element.value)
    expect(options).toEqual(['announcement', 'additions', 'maintenance', 'event', 'other'])
    wrapper.unmount()
  })

  it('ticks the box for an item already pinned', () => {
    const wrapper = mount(AdminNewsForm, {
      props: { initial: article({ pinned: true }), editingId: 1 },
    })

    const box = wrapper.find('.pt-check-row input[type="checkbox"]')
    expect(box.element.checked).toBe(true)
    wrapper.unmount()
  })

  it('leaves the box clear for an item that is not pinned', () => {
    const wrapper = mount(AdminNewsForm, {
      props: { initial: article(), editingId: 1 },
    })

    const box = wrapper.find('.pt-check-row input[type="checkbox"]')
    expect(box.element.checked).toBe(false)
    wrapper.unmount()
  })
})

describe('AdminNews.vue — pinned badge and type label', () => {
  it('flags only the pinned item', () => {
    const wrapper = mountList([article({ id: 1, pinned: true }), article({ id: 2 })])

    const rows = wrapper.findAll('.pt-news-row')
    expect(rows).toHaveLength(2)
    expect(rows[0].find('.pt-news-schedule--pinned').exists()).toBe(true)
    expect(rows[1].find('.pt-news-schedule--pinned').exists()).toBe(false)
    wrapper.unmount()
  })

  it('names the type through i18n instead of the stored value', () => {
    const wrapper = mountList([article({ type: 'maintenance' })])

    const badge = wrapper.find('.pt-news-badge-mini')
    expect(badge.text()).toBe('portal.news.types.maintenance')
    expect(badge.text()).not.toBe('maintenance')
    wrapper.unmount()
  })
})
