/**
 * The draft of a news item: what is written is kept by itself, found again when the window
 * closed by accident, and gone once published, deleted or thrown away on purpose.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { nextTick, ref } from 'vue'

const account = ref(null)
const confirm = vi.fn()
const showToast = vi.fn()
const api = { createNews: vi.fn(), updateNews: vi.fn(), deleteNews: vi.fn(), fetchNews: vi.fn() }
const news = ref([])

vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ user: account }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/portal/usePortalNews', () => ({
  usePortalNews: ({ past } = {}) => ({
    news: past ? ref([]) : news,
    failed: ref(false),
    hasMore: ref(false),
    loading: ref(false),
    ...api,
  }),
}))

import RichTextEditor from '@/components/common/rich-text/RichTextEditor.vue'
import AdminNews from '../AdminNews.vue'
import { mountInFrench } from '@/__tests__/pollFixtures'

const NOW = new Date('2027-01-01T14:32:00')
const DELAY = 500
const article = (changes = {}) => ({
  id: 1,
  title: 'Saved title',
  content: '<p>Saved text</p>',
  image_url: null,
  type: 'announcement',
  pinned: false,
  start_at: null,
  end_at: null,
  created_at: '2026-12-30T10:00:00Z',
  updated_at: '2026-12-30T10:00:00Z',
  ...changes,
})

let page
const buttons = () => page.findAll('button')
const button = text => buttons().find(one => one.text() === text)
const press = async text => {
  await button(text).trigger('click')
  await flushPromises()
}
const text = () => page.findComponent(RichTextEditor).vm.editor
const write = async html => {
  text().commands.setContent(html)
  await nextTick()
}
const field = name => page.get(`#${label(name).element.control.id}`)
const label = name => page.findAll('label').find(one => one.text() === name)
const openNew = () => press('Nouvelle actualité')
const openItem = async id => {
  const row = news.value.findIndex(item => item.id === id)
  await page.findAll('.pt-icon-btn--edit')[row].trigger('click')
}
const notice = () => page.find('.pt-draft')
const settle = async (ms = DELAY) => {
  await vi.advanceTimersByTimeAsync(ms)
}
const kept = () => Object.keys(localStorage).sort()
const show = (items = []) => {
  news.value = items
  page = mountInFrench(AdminNews)
}

beforeEach(() => {
  vi.useFakeTimers({ now: NOW })
  vi.clearAllMocks()
  localStorage.clear()
  account.value = { username: 'alice' }
  for (const call of Object.values(api)) call.mockResolvedValue({ success: true })
})
afterEach(() => {
  page.unmount()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('what is written', () => {
  it('is found again, every field of it, with its time', async () => {
    show()
    await openNew()
    expect(notice().exists()).toBe(false)
    await field('Titre').setValue('Happy new year')
    await write('<p>First <strong>line</strong></p><p>Second line</p>')
    await field('Type').setValue('event')
    await field("Adresse de l'image (optionnelle)").setValue('https://i.imgur.com/test.png')
    await field('Date de début (optionnelle)').setValue('2027-01-02T10:00')
    await field('Date de fin (optionnelle)').setValue('2027-01-09T10:00')
    await page.get('[role="switch"]').trigger('click')
    await settle()
    expect(page.get('.pt-draft-status').text()).toBe('Brouillon enregistré à 14:32')
    await press('Annuler')

    await openNew()
    expect(notice().text()).toContain('Brouillon du 1 janvier 2027 à 14:32 retrouvé.')
    expect(field('Titre').element.value).toBe('Happy new year')
    expect(text().getHTML()).toBe('<p>First <strong>line</strong></p><p>Second line</p>')
    expect(field('Type').element.value).toBe('event')
    expect(field("Adresse de l'image (optionnelle)").element.value).toBe(
      'https://i.imgur.com/test.png',
    )
    expect(field('Date de début (optionnelle)').element.value).toBe('2027-01-02T10:00')
    expect(field('Date de fin (optionnelle)').element.value).toBe('2027-01-09T10:00')
    expect(page.get('[role="switch"]').attributes('aria-checked')).toBe('true')
  })

  it('waits for a pause in the typing', async () => {
    show()
    await openNew()
    await field('Titre').setValue('H')
    await settle(DELAY - 100)
    await field('Titre').setValue('Ha')
    await settle(DELAY - 100)
    expect(kept()).toEqual([])
    await settle(100)
    expect(kept()).toEqual(['mk_news_draft:alice:new'])
  })

  it.each([
    ['the window closes', () => press('Annuler')],
    ['the page closes', () => window.dispatchEvent(new Event('pagehide'))],
    ['the page is put aside', () => document.dispatchEvent(new Event('visibilitychange'))],
    ['another page opens', () => page.unmount()],
  ])('is kept when %s before that pause', async (_, leave) => {
    show()
    await openNew()
    await field('Titre').setValue('Happy new year')
    await leave()
    expect(JSON.parse(localStorage.getItem('mk_news_draft:alice:new')).fields.title).toBe(
      'Happy new year',
    )
    localStorage.clear()
    await settle(DELAY * 2)
    expect(kept()).toEqual([])
  })

  it('leaves no draft once it is back to how the form opened', async () => {
    show([article()])
    await openItem(1)
    await field('Titre').setValue('Other title')
    await settle()
    expect(kept()).toHaveLength(1)
    await field('Titre').setValue('Saved title')
    await settle()
    expect(kept()).toEqual([])
    expect(page.find('.pt-draft-status').exists()).toBe(false)
  })

  it('has a draft for a new item and one for each item edited', async () => {
    show([article({ id: 2, title: 'Two' }), article({ id: 1, title: 'One' })])
    await openNew()
    await field('Titre').setValue('New draft')
    await press('Annuler')
    await openItem(2)
    expect(field('Titre').element.value).toBe('Two')
    await field('Titre').setValue('Two draft')
    await press('Annuler')
    await openItem(1)
    expect(notice().exists()).toBe(false)
    await press('Annuler')
    expect(kept()).toEqual(['mk_news_draft:alice:2', 'mk_news_draft:alice:new'])
    await openItem(2)
    expect(field('Titre').element.value).toBe('Two draft')
  })
})

describe('a draft found', () => {
  const draftOf = async changes => {
    show([article()])
    await openItem(1)
    await write('<p>Draft text</p>')
    await press('Annuler')
    page.unmount()
    show([article(changes)])
    await openItem(1)
  }

  it('is thrown away when asked for, once that is confirmed', async () => {
    await draftOf()
    confirm.mockResolvedValueOnce(false)
    await press('Reprendre la version enregistrée')
    expect(text().getText()).toBe('Draft text')

    confirm.mockResolvedValueOnce(true)
    await press('Reprendre la version enregistrée')
    await settle()
    expect(text().getText()).toBe('Saved text')
    expect(notice().exists()).toBe(false)
    expect(kept()).toEqual([])
    expect(document.activeElement).toBe(page.get('[role="dialog"]').element)
  })

  it('starts again from a blank form for a new item', async () => {
    show()
    await openNew()
    await field('Titre').setValue('New draft')
    await press('Annuler')
    await openNew()
    confirm.mockResolvedValueOnce(true)
    await press('Repartir de zéro')
    expect(field('Titre').element.value).toBe('')
    await press('Annuler')
    expect(kept()).toEqual([])
  })

  it('says it is older when the item was saved again since, even written further', async () => {
    await draftOf()
    expect(notice().text()).not.toContain('plus ancienne')
    page.unmount()

    await draftOf({ updated_at: '2026-12-31T08:00:00Z', content: '<p>Newer text</p>' })
    expect(notice().text()).toContain("ce brouillon part d'une version plus ancienne")
    await write('<p>Draft text, further</p>')
    await press('Annuler')
    await openItem(1)
    expect(notice().text()).toContain('plus ancienne')
  })
})

describe('the draft ends', () => {
  const change = async () => {
    show([article()])
    await openItem(1)
    await field('Titre').setValue('Other title')
  }

  it('with the publication, even when the last words were still waiting to be kept', async () => {
    await change()
    await press('Enregistrer')
    await settle()
    expect(page.find('[role="dialog"]').exists()).toBe(false)
    expect(kept()).toEqual([])
  })

  it('with a publication that ends once the page was left', async () => {
    let publish
    api.updateNews.mockReturnValueOnce(new Promise(resolve => (publish = resolve)))
    await change()
    await press('Enregistrer')
    page.unmount()
    expect(kept()).toHaveLength(1)
    publish({ success: true })
    await flushPromises()
    expect(kept()).toEqual([])
    expect(showToast).toHaveBeenCalledWith('Enregistré', 'ok')
  })

  it('but not with a refused one', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.updateNews.mockRejectedValueOnce(new Error('http_500'))
    await change()
    await press('Enregistrer')
    await settle()
    expect(page.get('[role="alert"]').text()).not.toBe('')
    expect(kept()).toEqual(['mk_news_draft:alice:1'])
  })

  it('with the item it belongs to', async () => {
    await change()
    await press('Annuler')
    expect(kept()).toHaveLength(1)
    confirm.mockResolvedValueOnce(true)
    await page.get('.pt-icon-btn--danger').trigger('click')
    await flushPromises()
    expect(kept()).toEqual([])
  })
})

describe('two tabs on the same draft', () => {
  const KEY = 'mk_news_draft:alice:new'
  const title = () => JSON.parse(localStorage.getItem(KEY)).fields.title
  const writeElsewhere = words => {
    const draft = JSON.parse(localStorage.getItem(KEY))
    draft.fields.title = words
    localStorage.setItem(KEY, JSON.stringify(draft))
  }
  // What the other one does once it has published, and what the browser says of it here.
  const publishElsewhere = (said = {}) => {
    const event = { key: KEY, oldValue: localStorage.getItem(KEY), newValue: null, ...said }
    localStorage.removeItem(KEY)
    window.dispatchEvent(new StorageEvent('storage', event))
  }
  const writeHere = async () => {
    show()
    await openNew()
    await field('Titre').setValue('Written here')
    await settle()
  }

  const LEAVING = [
    ['its window closes', () => press('Annuler')],
    ['its page closes', () => window.dispatchEvent(new Event('pagehide'))],
    ['it is shown again', () => document.dispatchEvent(new Event('visibilitychange'))],
  ]

  it.each(LEAVING)('keep what one wrote when the other published more: %s', async (_, then) => {
    await writeHere()
    writeElsewhere('Written there')
    publishElsewhere()
    await then()
    expect(title()).toBe('Written here')
  })

  it.each(LEAVING)('bring nothing back of what the other published: %s', async (_, then) => {
    await writeHere()
    publishElsewhere()
    await nextTick()
    expect(page.find('.pt-draft-status').exists()).toBe(false)
    await then()
    expect(kept()).toEqual([])
  })

  it('keep what one goes on writing once the other has published', async () => {
    await writeHere()
    publishElsewhere()
    await field('Titre').setValue('Written here, further')
    await settle()
    expect(title()).toBe('Written here, further')
  })

  it.each([
    ['another draft', { key: 'mk_news_draft:alice:1' }],
    ['a draft saved again', { newValue: '{}' }],
    ['no draft', { oldValue: 'not json' }],
  ])('keep what one wrote when the browser speaks of %s', async (_, said) => {
    await writeHere()
    publishElsewhere(said)
    await press('Annuler')
    expect(title()).toBe('Written here')
  })

  it('bring nothing back that was only read', async () => {
    show()
    await openNew()
    await field('Titre').setValue('Published')
    await press('Annuler')
    await openNew()
    expect(field('Titre').element.value).toBe('Published')
    publishElsewhere()
    await press('Annuler')
    expect(kept()).toEqual([])
  })
})

describe('a browser serving several people', () => {
  it('shows a draft to the account that wrote it, and to no other', async () => {
    show()
    await openNew()
    await field('Titre').setValue('Secret of Alice')
    // Signing out empties the account first, then leaves the page.
    account.value = null
    page.unmount()

    account.value = { username: 'bob' }
    show()
    await openNew()
    expect(notice().exists()).toBe(false)
    expect(field('Titre').element.value).toBe('')
    page.unmount()

    account.value = { username: 'alice' }
    show()
    await openNew()
    expect(field('Titre').element.value).toBe('Secret of Alice')
  })

  it('keeps nothing for an account it does not know', async () => {
    account.value = null
    show()
    await openNew()
    await field('Titre').setValue('Whose is it?')
    await settle()
    expect(kept()).toEqual([])
    expect(page.get('.pt-draft-status').text()).toContain('ne peut pas garder de brouillon')
  })
})

describe('a browser that keeps nothing', () => {
  it.each(['full', 'closed'])('says so and still publishes, its storage %s', async state => {
    const refuse = () => {
      throw new DOMException('refused', 'QuotaExceededError')
    }
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuse)
    if (state === 'closed') {
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuse)
      vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(refuse)
    }
    show()
    await openNew()
    await field('Titre').setValue('Happy new year')
    await settle()
    expect(page.get('.pt-draft-status').text()).toContain('ne peut pas garder de brouillon')
    await press('Enregistrer')
    expect(api.createNews).toHaveBeenCalledOnce()
    expect(page.find('[role="dialog"]').exists()).toBe(false)
  })

  it.each([
    'not json',
    'null',
    '[]',
    '{"savedAt": 1}',
    '{"savedAt": "x", "fields": {}}',
    JSON.stringify({ savedAt: 1, fields: { title: 3, content: '', type: 'event' } }),
    JSON.stringify({
      savedAt: 1,
      fields: {
        title: 'Title',
        content: '',
        type: 'unknown',
        image_url: '',
        pinned: false,
        start_at: '',
        end_at: '',
      },
    }),
  ])('opens a blank form on what is no draft: %s', async text => {
    localStorage.setItem('mk_news_draft:alice:new', text)
    show()
    await openNew()
    await nextTick()
    expect(notice().exists()).toBe(false)
    expect(field('Titre').element.value).toBe('')
  })
})
