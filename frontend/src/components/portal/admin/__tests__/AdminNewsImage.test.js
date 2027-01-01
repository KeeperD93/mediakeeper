/**
 * The image address of a news item: the field carries it both ways, and the
 * preview shows what the portal will show — or says the address does not load.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

// Partial: ``src/i18n.js``, pulled in by ``utils/datetime``, needs createI18n.
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: k => k }),
}))

import AdminNewsForm from '../AdminNewsForm.vue'
import NewsImageField from '../NewsImageField.vue'

const POSTER = 'https://image.tmdb.org/t/p/w500/test.jpg'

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

const imageField = wrapper => wrapper.find('input[inputmode="url"]')

const submitted = async (wrapper, address) => {
  await wrapper.find('.pt-input').setValue('Test news')
  if (address !== undefined) await imageField(wrapper).setValue(address)
  await wrapper.find('.pt-btn--primary').trigger('click')
  return wrapper.emitted('submit')[0][0]
}

describe('AdminNewsForm.vue — the image address', () => {
  it('carries the address that was typed', async () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })

    expect((await submitted(wrapper, POSTER)).image_url).toBe(POSTER)
    wrapper.unmount()
  })

  it('sends nothing when the field is left empty, so the image is cleared', async () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })

    expect((await submitted(wrapper, '   ')).image_url).toBeNull()
    wrapper.unmount()
  })

  it('fills the field from the item being edited', () => {
    const wrapper = mount(AdminNewsForm, {
      props: { initial: article({ image_url: POSTER }), editingId: 1 },
    })

    expect(imageField(wrapper).element.value).toBe(POSTER)
    wrapper.unmount()
  })
})

describe('AdminNewsForm.vue — the preview', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('waits for the typing to settle before fetching anything', async () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })

    await imageField(wrapper).setValue(POSTER)
    expect(wrapper.find('.pt-image-preview').exists()).toBe(false)

    vi.advanceTimersByTime(400)
    await wrapper.vm.$nextTick()
    expect(wrapper.find('.pt-image-preview img').attributes('src')).toBe(POSTER)
    wrapper.unmount()
  })

  it('goes away with the address', async () => {
    const wrapper = mount(AdminNewsForm, {
      props: { initial: article({ image_url: POSTER }), editingId: 1 },
    })
    vi.advanceTimersByTime(400)
    await wrapper.vm.$nextTick()
    expect(wrapper.find('.pt-image-preview').exists()).toBe(true)

    await imageField(wrapper).setValue('')
    expect(wrapper.find('.pt-image-preview').exists()).toBe(false)
    wrapper.unmount()
  })

  it('says so when the address does not load, then tries the next one', async () => {
    const wrapper = mount(AdminNewsForm, { props: { initial: null, editingId: null } })
    await imageField(wrapper).setValue('https://example.test/news.png')
    vi.advanceTimersByTime(400)
    await wrapper.vm.$nextTick()

    await wrapper.find('.pt-image-preview img').trigger('error')
    expect(wrapper.find('.pt-image-preview').text()).toBe('portal.admin.news.imagePreviewFailed')
    expect(wrapper.find('.pt-image-preview img').exists()).toBe(false)

    await imageField(wrapper).setValue(POSTER)
    vi.advanceTimersByTime(400)
    await wrapper.vm.$nextTick()
    expect(wrapper.find('.pt-image-preview img').attributes('src')).toBe(POSTER)
    wrapper.unmount()
  })

  it('drops its pending timer when the window closes', async () => {
    const wrapper = mount(NewsImageField, { props: { modelValue: '' } })
    await wrapper.setProps({ modelValue: POSTER })
    expect(vi.getTimerCount()).toBe(1)

    wrapper.unmount()

    expect(vi.getTimerCount()).toBe(0)
  })
})
