/**
 * A refused save on the admin news screen: the server's reason reaches the form
 * instead of nothing at all, the window stays open to be corrected, and neither
 * a save nor a deletion claims success when the server wrote nothing.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { TOAST_TYPE } from '@/constants/toast'

// Partial: ``src/i18n.js``, pulled in by ``utils/datetime``, needs createI18n.
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: k => k }),
}))

const fetchNews = vi.fn()
const createNews = vi.fn()
const updateNews = vi.fn()
const deleteNews = vi.fn()
const showToast = vi.fn()
const confirmMock = vi.fn()
const news = ref([])
/** What is on show, and the history: read together. */
const LISTS = 2

vi.mock('@/composables/portal/usePortalNews', () => ({
  usePortalNews: ({ past } = {}) => ({
    news: past ? ref([]) : news,
    failed: ref(false),
    hasMore: ref(false),
    loading: ref(false),
    fetchNews,
    createNews,
    updateNews,
    deleteNews,
  }),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ showToast }),
}))

vi.mock('@/composables/useConfirm', () => ({
  useConfirm: () => confirmMock,
}))

// This screen words the codes it knows, an ended session has no text (the page is
// leaving), anything else names the action that failed.
vi.mock('@/composables/useApi', () => ({
  resolveScopedError: (scope, code, fallbackKey) => {
    if (code === 'session_ended') return ''
    return ['start_at_must_precede_end_at', 'validation_failed', 'not_found'].includes(code)
      ? `${scope}.${code}`
      : fallbackKey
  },
}))

import AdminNews from '../AdminNews.vue'
import AdminNewsForm from '../AdminNewsForm.vue'

const payload = {
  title: 'Test news',
  content: 'First paragraph.',
  type: 'announcement',
  pinned: false,
  start_at: null,
  end_at: null,
}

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

/** The list with its form open, as clicking "new item" leaves it. */
async function mountWithForm(items = []) {
  news.value = items
  const wrapper = mount(AdminNews, { global: { stubs: { PortalLoadMore: true } } })
  await wrapper.find('.pt-news-header .pt-btn--primary').trigger('click')
  return wrapper
}

describe('AdminNews.vue — a refused save', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    confirmMock.mockResolvedValue(true)
    news.value = []
  })

  it('hands the form the reason and keeps the window open', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    createNews.mockRejectedValueOnce(new Error('start_at_must_precede_end_at'))
    const wrapper = await mountWithForm()

    wrapper.findComponent(AdminNewsForm).vm.$emit('submit', payload)
    await flushPromises()

    const form = wrapper.findComponent(AdminNewsForm)
    expect(form.exists()).toBe(true)
    expect(form.props('errorMessage')).toBe('portal.admin.news.errors.start_at_must_precede_end_at')
    expect(showToast).not.toHaveBeenCalled()
    expect(fetchNews).toHaveBeenCalledTimes(LISTS) // the first load only
    wrapper.unmount()
  })

  it('names the failed action when the answer carries no reason', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    createNews.mockRejectedValueOnce(new Error('http_500'))
    const wrapper = await mountWithForm()

    wrapper.findComponent(AdminNewsForm).vm.$emit('submit', payload)
    await flushPromises()

    expect(wrapper.findComponent(AdminNewsForm).props('errorMessage')).toBe(
      'common.apiError.saveFailed',
    )
    wrapper.unmount()
  })

  it('stays quiet when the session ended mid-save', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    createNews.mockRejectedValueOnce(new Error('session_ended'))
    const wrapper = await mountWithForm()

    wrapper.findComponent(AdminNewsForm).vm.$emit('submit', payload)
    await flushPromises()

    expect(showToast).not.toHaveBeenCalled()
    expect(fetchNews).toHaveBeenCalledTimes(LISTS)
    expect(wrapper.findComponent(AdminNewsForm).props('errorMessage')).toBe('')
    wrapper.unmount()
  })

  it('closes the window and reloads once the server took it', async () => {
    createNews.mockResolvedValueOnce({ success: true, id: 1 })
    const wrapper = await mountWithForm()

    wrapper.findComponent(AdminNewsForm).vm.$emit('submit', payload)
    await flushPromises()

    expect(wrapper.findComponent(AdminNewsForm).exists()).toBe(false)
    expect(showToast).toHaveBeenCalledWith('common.saved', TOAST_TYPE.OK)
    expect(fetchNews).toHaveBeenCalledTimes(2 * LISTS)
    wrapper.unmount()
  })

  it('holds the form while the answer is on its way', async () => {
    let answer
    createNews.mockReturnValueOnce(
      new Promise(resolve => {
        answer = resolve
      }),
    )
    const wrapper = await mountWithForm()

    wrapper.findComponent(AdminNewsForm).vm.$emit('submit', payload)
    await nextTick()
    expect(wrapper.findComponent(AdminNewsForm).props('busy')).toBe(true)

    answer({ success: true, id: 1 })
    await flushPromises()
    expect(wrapper.findComponent(AdminNewsForm).exists()).toBe(false)
    wrapper.unmount()
  })

  it('clears the previous reason when the admin tries again', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    createNews.mockRejectedValueOnce(new Error('validation_failed'))
    const wrapper = await mountWithForm()
    const form = wrapper.findComponent(AdminNewsForm)

    form.vm.$emit('submit', payload)
    await flushPromises()
    expect(form.props('errorMessage')).toBe('portal.admin.news.errors.validation_failed')

    createNews.mockResolvedValueOnce({ success: true, id: 1 })
    form.vm.$emit('submit', payload)
    await nextTick()
    expect(form.props('errorMessage')).toBe('')
    await flushPromises()
    wrapper.unmount()
  })

  it('sends an edit through update and reports its refusal too', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    updateNews.mockRejectedValueOnce(new Error('not_found'))
    news.value = [article()]
    const wrapper = mount(AdminNews, { global: { stubs: { PortalLoadMore: true } } })
    await wrapper.find('.pt-icon-btn--edit').trigger('click')

    wrapper.findComponent(AdminNewsForm).vm.$emit('submit', payload)
    await flushPromises()

    expect(updateNews).toHaveBeenCalledWith(1, payload)
    expect(createNews).not.toHaveBeenCalled()
    expect(wrapper.findComponent(AdminNewsForm).props('errorMessage')).toBe(
      'portal.admin.news.errors.not_found',
    )
    wrapper.unmount()
  })
})

describe('AdminNews.vue — a refused deletion', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    confirmMock.mockResolvedValue(true)
    news.value = [article()]
  })

  it('says why instead of claiming success', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    deleteNews.mockRejectedValueOnce(new Error('not_found'))
    const wrapper = mount(AdminNews, { global: { stubs: { PortalLoadMore: true } } })

    await wrapper.find('.pt-icon-btn--danger').trigger('click')
    await flushPromises()

    expect(showToast).toHaveBeenCalledWith('portal.admin.news.errors.not_found', TOAST_TYPE.ERR)
    expect(fetchNews).toHaveBeenCalledTimes(LISTS)
    wrapper.unmount()
  })

  it('stays quiet when the session ended mid-deletion', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    deleteNews.mockRejectedValueOnce(new Error('session_ended'))
    const wrapper = mount(AdminNews, { global: { stubs: { PortalLoadMore: true } } })

    await wrapper.find('.pt-icon-btn--danger').trigger('click')
    await flushPromises()

    expect(showToast).toHaveBeenCalledExactlyOnceWith('', TOAST_TYPE.ERR)
    expect(fetchNews).toHaveBeenCalledTimes(LISTS)
    wrapper.unmount()
  })
})

describe('AdminNewsForm.vue — showing the reason', () => {
  it('shows nothing until there is a reason', () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })

    expect(wrapper.find('.pt-form-error').exists()).toBe(false)
    wrapper.unmount()
  })

  it('announces the reason it was given', () => {
    const wrapper = mount(AdminNewsForm, {
      props: { initial: null, editingId: null, errorMessage: 'The end date must come first.' },
    })

    const banner = wrapper.find('.pt-form-error')
    expect(banner.text()).toBe('The end date must come first.')
    expect(banner.attributes('role')).toBe('alert')
    wrapper.unmount()
  })

  it('locks the save button and every way out while saving', async () => {
    const wrapper = mount(AdminNewsForm, {
      props: { initial: null, editingId: null, busy: true },
    })
    await wrapper.find('.pt-input').setValue('Test news')

    await wrapper.find('.pt-btn--primary').trigger('click')
    expect(wrapper.emitted('submit')).toBeUndefined()
    expect(wrapper.find('.pt-btn--primary').attributes('aria-disabled')).toBe('true')
    expect(wrapper.find('.pt-popup-close').attributes('disabled')).toBeDefined()
    expect(wrapper.find('.pt-popup-footer .pt-btn').attributes('disabled')).toBeDefined()

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(wrapper.emitted('close')).toBeUndefined()
    wrapper.unmount()
  })
})
