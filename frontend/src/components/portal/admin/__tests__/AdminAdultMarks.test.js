/**
 * Admin queue of the titles reported as adult: the three tabs, what a row says,
 * the decision sent to the server and what the screen does with its answer.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'
import { TOAST_TYPE } from '@/constants/toast'

const h = vi.hoisted(() => ({ apiGet: vi.fn(), apiPatch: vi.fn(), showToast: vi.fn() }))

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: h.apiGet, apiPatch: h.apiPatch }),
  resolveApiError: (code, fallbackKey) => `error:${code}|${fallbackKey}`,
  resolveScopedError: (scope, code, fallbackKey) => `error:${scope}.${code}|${fallbackKey}`,
}))

import AdminAdultMarks from '@/components/portal/admin/AdminAdultMarks.vue'
import { ADULT_MARKS_REVIEW_EVENT } from '@/constants/adultMarks'

const URL = '/api/portal/admin/adult-marks'
const mark = (over = {}) => ({
  id: 1,
  tmdb_id: 12345,
  media_type: 'movie',
  title: 'Test Movie',
  year: 2024,
  poster_url: 'https://image.tmdb.org/t/p/w300/a.jpg',
  status: 'pending',
  reporters: ['Alice'],
  reviewer: null,
  created_at: '2026-01-02T10:00:00Z',
  reviewed_at: null,
  requested: false,
  ...over,
})

let wrapper

async function mountWith(items) {
  h.apiGet.mockResolvedValue({ items })
  const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
  wrapper = mount(AdminAdultMarks, { global: { plugins: [i18n] }, attachTo: document.body })
  await flushPromises()
  return wrapper
}

const rows = () => wrapper.findAll('.amr-row')
const button = label => wrapper.findAll('button').find(b => b.text() === label)

async function openTab(label, items) {
  h.apiGet.mockResolvedValue({ items })
  await wrapper
    .findAll('[role="tab"]')
    .find(tab => tab.text().startsWith(label))
    .trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  h.apiPatch.mockResolvedValue({})
})
afterEach(() => wrapper.unmount())

describe('AdminAdultMarks — list', () => {
  it('opens on the titles that wait and says who reported each', async () => {
    await mountWith([mark(), mark({ id: 2, title: 'Test Series', media_type: 'tv' })])

    expect(h.apiGet).toHaveBeenCalledWith(`${URL}?status=pending`)
    expect(rows()).toHaveLength(2)
    expect(rows()[0].find('.amr-title').text()).toContain('Test Movie (2024)')
    expect(rows()[0].find('.amr-title').attributes('href')).toBe(
      'https://www.themoviedb.org/movie/12345?language=fr',
    )
    expect(rows().map(r => r.find('.amr-pill--type').text())).toEqual(['Film', 'Série'])
    expect(rows()[0].find('.amr-who').text()).toContain('Signalé par Alice')
    expect(wrapper.find('.mk-tab.active .mk-tab-label').text()).toBe('En attente')
    expect(wrapper.find('.mk-tab.active .mk-tab-badge').text()).toBe('2')
  })

  it('says a title is already requested, and that a reporter is gone', async () => {
    await mountWith([mark({ requested: true, reporters: [] })])

    expect(rows()[0].find('.amr-pill--requested').text()).toBe('Déjà demandé')
    expect(rows()[0].find('.amr-who').text()).toContain('Signalé par un compte supprimé')
  })

  it('names everybody who reported the title', async () => {
    await mountWith([mark({ reporters: ['Alice', 'Bob', 'Carol'] })])

    expect(rows()[0].find('.amr-who').text()).toContain('Signalé par Alice, Bob et Carol le')
  })

  it('has its own words for each empty tab', async () => {
    await mountWith([])
    expect(wrapper.find('.mk-empty-title').text()).toBe('Aucun titre à vérifier.')
    await openTab('Validés', [])
    expect(wrapper.find('.mk-empty-title').text()).toBe('Aucun titre validé.')
    await openTab('Refusés', [])
    expect(wrapper.find('.mk-empty-title').text()).toBe('Aucun titre refusé.')
  })

  it('offers to try again when the list cannot be read', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    h.apiGet.mockRejectedValueOnce(new Error('http_500'))
    const i18n = createI18n({ legacy: false, locale: 'fr', messages: { fr, en } })
    wrapper = mount(AdminAdultMarks, { global: { plugins: [i18n] }, attachTo: document.body })
    await flushPromises()
    expect(rows()).toHaveLength(0)

    h.apiGet.mockResolvedValue({ items: [mark()] })
    await button('Réessayer').trigger('click')
    await flushPromises()

    expect(rows()).toHaveLength(1)
  })

  it('does not count the rows of the tab left behind while the new one loads', async () => {
    await mountWith([])
    await openTab('Validés', [mark({ status: 'confirmed' }), mark({ id: 2, status: 'confirmed' })])
    h.apiGet.mockImplementationOnce(() => new Promise(() => {}))
    await wrapper.findAll('[role="tab"]')[0].trigger('click')

    expect(wrapper.find('.mk-tab-badge').exists()).toBe(false)
  })

  it.each(['En attente', 'Validés'])(
    'called by the bell from "%s", shows what waits now',
    async from => {
      await mountWith([])
      if (from !== 'En attente') await openTab(from, [mark({ status: 'confirmed' })])
      h.apiGet.mockClear()
      h.apiGet.mockResolvedValue({ items: [mark({ title: 'Just reported' })] })

      window.dispatchEvent(new Event(ADULT_MARKS_REVIEW_EVENT))
      await flushPromises()

      expect(h.apiGet).toHaveBeenCalledExactlyOnceWith(`${URL}?status=pending`)
      expect(wrapper.find('.mk-tab.active .mk-tab-label').text()).toBe('En attente')
      expect(rows()[0].find('.amr-title').text()).toContain('Just reported')
    },
  )

  it('never shows the answer of the tab left behind', async () => {
    await mountWith([])
    let answerLate
    h.apiGet.mockImplementationOnce(() => new Promise(resolve => (answerLate = resolve)))
    await wrapper.findAll('[role="tab"]')[1].trigger('click')
    await openTab('Refusés', [mark({ status: 'rejected', title: 'Refused' })])
    answerLate({ items: [mark({ status: 'confirmed', title: 'Late' })] })
    await flushPromises()

    expect(rows().map(r => r.find('.amr-title').text())).toEqual([
      expect.stringContaining('Refused'),
    ])
  })
})

describe('AdminAdultMarks — decisions', () => {
  it.each([
    ['En attente', 'pending', 'Valider', 'confirmed'],
    ['En attente', 'pending', 'Refuser', 'rejected'],
    ['Validés', 'confirmed', 'Annuler la validation', 'rejected'],
    ['Refusés', 'rejected', 'Valider quand même', 'confirmed'],
  ])('%s: "%s" row, "%s" asks for %s', async (tab, from, label, wanted) => {
    await mountWith([mark({ status: from })])
    if (from !== 'pending') await openTab(tab, [mark({ status: from, reviewer: 'Bob' })])

    await button(label).trigger('click')
    await flushPromises()

    expect(h.apiPatch).toHaveBeenCalledExactlyOnceWith(`${URL}/1`, {
      status: wanted,
      expected: from,
    })
    expect(rows()).toHaveLength(0)
    const [message, type] = h.showToast.mock.calls[0]
    expect(message).toContain('Test Movie')
    expect(message).toContain(wanted === 'confirmed' ? 'masqué' : 'visible')
    expect(type).toBe(TOAST_TYPE.OK)
  })

  it('only offers what makes sense for the state of the row', async () => {
    await mountWith([mark()])
    const labels = () =>
      rows()[0]
        .findAll('button')
        .map(b => b.text())
    expect(labels()).toEqual(['Valider', 'Refuser'])
    await openTab('Validés', [mark({ status: 'confirmed', reviewed_at: '2026-01-03T10:00:00Z' })])
    expect(labels()).toEqual(['Annuler la validation'])
    await openTab('Refusés', [mark({ status: 'rejected', reviewed_at: '2026-01-03T10:00:00Z' })])
    expect(labels()).toEqual(['Valider quand même'])
  })

  it('names the title in each button, after the words shown on it', async () => {
    await mountWith([mark()])
    const names = () =>
      rows()[0]
        .findAll('button')
        .map(b => b.attributes('aria-label'))
    expect(names()).toEqual(['Valider : « Test Movie »', 'Refuser : « Test Movie »'])
    await openTab('Validés', [mark({ status: 'confirmed' })])
    expect(names()).toEqual(['Annuler la validation : « Test Movie »'])
    await openTab('Refusés', [mark({ status: 'rejected' })])
    expect(names()).toEqual(['Valider quand même : « Test Movie »'])
  })

  it('hands the focus over to the next row, then to the tab', async () => {
    await mountWith([mark(), mark({ id: 2, title: 'Second' }), mark({ id: 3, title: 'Third' })])
    const decideOn = async index => {
      const target = rows()[index].find('button')
      target.element.focus()
      await target.trigger('click')
      await flushPromises()
    }
    const focused = () => document.activeElement.getAttribute('aria-label')

    await decideOn(1)
    expect(focused()).toBe('Valider : « Third »')
    await decideOn(1)
    expect(focused()).toBe('Valider : « Test Movie »')
    await decideOn(0)
    expect(document.activeElement).toBe(wrapper.find('.mk-tab.active').element)
  })

  it('says who decided and when, on both reviewed tabs', async () => {
    const reviewed = { reviewer: 'Bob', reviewed_at: '2026-01-03T10:00:00Z' }
    const lines = () =>
      rows()[0]
        .findAll('.amr-who')
        .map(line => line.text())
    await mountWith([mark()])
    expect(lines()).toEqual(['Signalé par Alice le 02/01/2026'])
    await openTab('Validés', [mark({ status: 'confirmed', ...reviewed })])
    expect(lines()).toEqual(['Signalé par Alice le 02/01/2026', 'Validé par Bob le 03/01/2026'])
    await openTab('Refusés', [mark({ status: 'rejected', ...reviewed })])
    expect(lines()[1]).toBe('Refusé par Bob le 03/01/2026')
  })

  it('freezes the row being decided, not its neighbours', async () => {
    let finish
    h.apiPatch.mockImplementation(() => new Promise(resolve => (finish = resolve)))
    await mountWith([mark(), mark({ id: 2 })])

    await rows()[0].find('button').trigger('click')

    expect(
      rows()[0]
        .findAll('button')
        .every(b => b.element.disabled),
    ).toBe(true)
    expect(
      rows()[1]
        .findAll('button')
        .some(b => b.element.disabled),
    ).toBe(false)
    finish({})
    await flushPromises()
  })

  it.each([
    ['adult_mark_already_reviewed', 2],
    ['adult_mark_not_found', 2],
    ['http_500', 1],
  ])('says why on %s, and reloads a list out of date', async (code, loads) => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await mountWith([mark()])
    h.apiPatch.mockRejectedValue(new Error(code))

    await button('Valider').trigger('click')
    await flushPromises()

    expect(h.showToast).toHaveBeenCalledExactlyOnceWith(
      `error:portal.admin.adultMarks.errors.${code}|common.apiError.saveFailed`,
      TOAST_TYPE.ERR,
    )
    expect(h.apiGet).toHaveBeenCalledTimes(loads)
    expect(rows()).toHaveLength(1)
    expect(button('Valider').element.disabled).toBe(false)
    if (code === 'http_500') expect(document.activeElement).toBe(button('Valider').element)
  })
})
