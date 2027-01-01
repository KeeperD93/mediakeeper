/** The text of a news item in its form: how long it is, and its preview as the members get it. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'

const previewNews = vi.fn()
vi.mock('@/composables/portal/usePortalNews', () => ({ usePortalNews: () => ({ previewNews }) }))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ user: { value: null } }) }))

import RichTextEditor from '@/components/common/rich-text/RichTextEditor.vue'
import DigestCompactNews from '@/components/portal/daily-digest/DigestCompactNews.vue'
import DigestNews from '@/components/portal/daily-digest/DigestNews.vue'
import { mountInFrench } from '@/__tests__/pollFixtures'
import AdminNewsForm from '../AdminNewsForm.vue'

const ITEM = {
  title: 'Happy new year',
  content: '<p>Hello</p>',
  type: 'event',
  image_url: 'https://i.imgur.com/test.png',
  pinned: true,
  start_at: '2027-01-02T09:00:00.000Z',
  end_at: null,
}

let form
const open = (changes = {}) => {
  form = mountInFrench(AdminNewsForm, { props: { initial: { ...ITEM, ...changes }, editingId: 1 } })
}
const button = text => form.findAll('button').find(one => one.text() === text)
const press = async text => {
  await button(text).trigger('click')
  await flushPromises()
}
const write = async html => {
  form.findComponent(RichTextEditor).vm.editor.commands.setContent(html)
  await nextTick()
}

beforeEach(() => {
  vi.clearAllMocks()
  previewNews.mockResolvedValue({ content: '<p>Filtered by the server</p>' })
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} }) // prettier-ignore
})
afterEach(() => {
  form.unmount()
  vi.unstubAllGlobals()
})

describe('the preview', () => {
  it('shows what the server gives back, in both views, and never the text typed here', async () => {
    open()
    await write('<p>Typed here</p>')
    await press('Aperçu')

    expect(previewNews).toHaveBeenCalledExactlyOnceWith('<p>Typed here</p>')
    for (const view of [DigestNews, DigestCompactNews]) {
      const shown = form.getComponent(view)
      expect(shown.text()).toContain('Filtered by the server')
      expect(shown.text()).toContain('Happy new year')
      expect(shown.text()).not.toContain('Typed here')
      expect(shown.get('img').attributes('src')).toBe(ITEM.image_url)
    }
  })

  it.each([
    ['the day it was created', '2026-12-30T12:00:00Z', '30 déc.'],
    ['today for a new one', undefined, '1 janv.'],
  ])('is dated as the published item will be: %s', async (_, created_at, date) => {
    vi.useFakeTimers({ now: new Date('2027-01-01T12:00:00Z'), toFake: ['Date'] })
    open({ created_at })
    await press('Aperçu')
    expect(form.get('.dd-news-date').text()).toBe(date)
    expect(form.get('.ddc-when').text()).toBe(date)
    vi.useRealTimers()
  })

  it('goes back to the text as it was left, and sends that', async () => {
    open()
    await write('<p>Typed here</p>')
    await press('Aperçu')
    expect(form.get('.rte').isVisible()).toBe(false)
    await press('Retour')
    expect(form.findComponent(DigestNews).exists()).toBe(false)
    expect(form.get('.rte').isVisible()).toBe(true)
    await press('Enregistrer')
    expect(form.emitted('submit')[0][0]).toMatchObject({ ...ITEM, content: '<p>Typed here</p>' })
  })

  it('says why it is refused, until the next try', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    previewNews.mockRejectedValueOnce(new Error('content_required'))
    open()
    await press('Aperçu')
    expect(form.get('[role="alert"]').text()).toBe('Le contenu est obligatoire.')
    expect(form.findComponent(DigestNews).exists()).toBe(false)

    previewNews.mockRejectedValueOnce(new Error('http_500'))
    await press('Aperçu')
    expect(form.get('[role="alert"]').text()).toBe("L'aperçu n'a pas pu être préparé.")
    await press('Enregistrer')
    expect(form.find('[role="alert"]').exists()).toBe(false)
  })
})

describe('the length', () => {
  const counter = () => form.get('.pt-field-count').text().replace(/\s/g, ' ')

  it('counts the letters and not their formatting', async () => {
    open()
    await write('<p><strong>Hello</strong> <em>you</em></p><ul><li><p>A &amp; B</p></li></ul>')
    expect(counter()).toBe('14 / 10 000 caractères')
  })

  it('holds the save and the preview back beyond the limit', async () => {
    open()
    await write(`<p>${'a'.repeat(10_000)}</p>`)
    expect(button('Enregistrer').element.disabled).toBe(false)
    await write(`<p>${'a'.repeat(10_001)}</p>`)
    expect(form.get('.pt-field-count').classes()).toContain('pt-field-count--over')
    expect(button('Enregistrer').element.disabled).toBe(true)
    expect(button('Aperçu').element.disabled).toBe(true)
  })

  it('says it is the formatting when that alone is too heavy', async () => {
    open()
    const words = '<strong>a</strong><em>b</em>'.repeat(4_000)
    await write(`<p>${words}</p>`)
    expect(counter()).toContain('Trop de mise en forme')
    expect(button('Enregistrer').element.disabled).toBe(true)
  })
})
