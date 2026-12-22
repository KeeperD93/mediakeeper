/**
 * « Who watched this title »: asked and shown for an administrator only, five faces
 * then « +N », and a window that tells everything about each viewer.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const h = vi.hoisted(() => ({ apiGet: vi.fn(), profile: { value: null } }))

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: h.profile }),
}))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet: h.apiGet }) }))

import TitleViewers from '@/components/portal/detail/viewers/TitleViewers.vue'

const FILM = { tmdb_id: 12345, media_type: 'movie', title: 'Test Movie' }
const SERIES = { tmdb_id: 67890, media_type: 'tv', title: 'Test Series' }

let wrapper

const viewer = (id, values = {}) => ({
  user_id: id,
  display_name: `Viewer ${id}`,
  badge: null,
  avatar_url: null,
  tier: 'bronze',
  progress: 100,
  episodes_seen: null,
  completions: 1,
  imported: 0,
  launches: 1,
  watched_seconds: 6000,
  last_watched_at: '2026-03-05T20:00:00+00:00',
  ...values,
})
const started = (id, values = {}) => viewer(id, { completions: 0, progress: 40, ...values })
const answer = (viewers, episodesAvailable = null) => ({
  viewers,
  episodes_available: episodesAvailable,
})

// What a screen reader says: the words, not the faces nor « +N ».
const spoken = node => node.findAll(':scope > :not([aria-hidden])').map(text).join(' ')

async function open(media = FILM, locale = 'fr') {
  const i18n = createI18n({ legacy: false, locale, messages: { fr, en } })
  wrapper = mount(TitleViewers, {
    props: { media },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
    attachTo: document.body,
  })
  await flushPromises()
}

const pile = () => wrapper.find('.tvp')
const dialog = () => wrapper.find('[role="dialog"]')
const text = node => node.text().replace(/\s+/g, ' ')

async function openWindow(...args) {
  await open(...args)
  pile().element.focus()
  await pile().trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  h.profile.value = { role: 'admin' }
  h.apiGet.mockResolvedValue(answer([viewer(1)]))
})
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('TitleViewers — the banner', () => {
  it.each(['viewer', 'moderator', undefined])('asks nothing for a %s', async role => {
    h.profile.value = role ? { role } : null
    await open()

    expect(h.apiGet).not.toHaveBeenCalled()
    expect(wrapper.text()).toBe('')
    expect(wrapper.find('button').exists()).toBe(false)
  })

  it('asks once, for this title', async () => {
    await open()
    expect(h.apiGet).toHaveBeenCalledExactlyOnceWith('/api/portal/catalog/viewers/movie/12345')
  })

  it('shows five faces then how many more, only of those who finished it', async () => {
    h.apiGet.mockResolvedValue(
      answer([started(99), ...Array.from({ length: 7 }, (_, i) => viewer(i + 1))]),
    )
    await open()

    const faces = pile().findAll('.tvp-avatar')
    expect(faces.map(face => face.attributes('aria-label'))).toEqual(
      [1, 2, 3, 4, 5].map(id => `Viewer ${id}`),
    )
    expect(pile().find('.tvp-more').text()).toBe('+2')
    expect(spoken(pile())).toBe('Vu par 7 personnes, voir le détail')
  })

  it('shows no « +N » for five', async () => {
    h.apiGet.mockResolvedValue(answer([1, 2, 3, 4, 5].map(id => viewer(id))))
    await open()
    expect(pile().findAll('.tvp-avatar')).toHaveLength(5)
    expect(pile().find('.tvp-more').exists()).toBe(false)
  })

  it('says how many started it when nobody finished', async () => {
    h.apiGet.mockResolvedValue(answer([started(1), started(2)]))
    await open()
    expect(text(pile())).toBe('Lancé par 2 personnes')
    expect(pile().find('.tvp-avatar').exists()).toBe(false)
  })

  it('shows nothing when nobody started it', async () => {
    h.apiGet.mockResolvedValue(answer([]))
    await open()
    expect(pile().exists()).toBe(false)
  })
})

describe('TitleViewers — the window', () => {
  it('tells everything about each viewer of a film, those who only started included', async () => {
    h.apiGet.mockResolvedValue(
      answer([
        started(1, { launches: 3, watched_seconds: 2400 }),
        viewer(2, { completions: 2, launches: 4, watched_seconds: 13200, badge: 'admin' }),
      ]),
    )
    await openWindow()

    const [first, second] = dialog().findAll('.tvr')
    expect(first.find('[role="progressbar"]').attributes('aria-valuenow')).toBe('40')
    expect(first.findAll('.tvr-figures li').map(text)).toEqual([
      'Jamais vu en entier',
      'Lancé 3 fois',
      'Temps regardé : 40min',
      'Dernier visionnage : 5 mars 2026',
    ])
    expect(text(first.find('.tvr-progress'))).toBe('40 %')
    expect(second.findAll('.tvr-figures li').map(text).slice(0, 3)).toEqual([
      'Vu 2 fois',
      'Lancé 4 fois',
      'Temps regardé : 3h 40min',
    ])
    expect(second.find('.mk-staff-badge').exists()).toBe(true)
  })

  it('counts the episodes of a series among those available', async () => {
    h.apiGet.mockResolvedValue(
      answer([viewer(1, { episodes_seen: 3, progress: 12, completions: 5 })], 24),
    )
    await openWindow(SERIES)

    const bar = dialog().find('[role="progressbar"]')
    expect(bar.attributes('aria-valuetext')).toBe('3 / 24 épisodes vus')
    expect(bar.find('.tvr-fill').attributes('style')).toContain('12%')
    expect(text(dialog().find('.tvw-legend'))).toContain('revisionnages compris')
  })

  it('draws no bar it cannot fill', async () => {
    h.apiGet.mockResolvedValue(answer([viewer(1, { episodes_seen: 3, progress: null })]))
    await openWindow(SERIES)
    expect(dialog().find('[role="progressbar"]').exists()).toBe(false)
    expect(text(dialog().find('.tvr-progress'))).toBe('3 épisodes vus')
    wrapper.unmount()

    h.apiGet.mockResolvedValue(answer([started(1, { progress: null })]))
    await openWindow()
    expect(text(dialog().find('.tvr-progress'))).toBe('Avancement inconnu')
  })

  it('says an imported viewing has no known end, never that it was not finished', async () => {
    h.apiGet.mockResolvedValue(
      answer([
        started(1, { imported: 1, progress: null }),
        viewer(2, { imported: 3, completions: 1, launches: 4 }),
      ]),
    )
    await openWindow()

    const [first, second] = dialog().findAll('.tvr')
    expect(text(first.find('.tvr-progress'))).toBe('Avancement inconnu')
    expect(first.findAll('.tvr-figures li').map(text).slice(0, 2)).toEqual([
      '1 visionnage importé, fin inconnue',
      'Lancé 1 fois',
    ])
    expect(second.findAll('.tvr-figures li').map(text).slice(0, 3)).toEqual([
      'Vu 1 fois',
      '3 visionnages importés, fin inconnue',
      'Lancé 4 fois',
    ])
  })

  it('reads in English too', async () => {
    h.apiGet.mockResolvedValue(answer([viewer(1, { launches: 2 })]))
    await openWindow(FILM, 'en')
    expect(spoken(pile())).toBe('Watched by 1 person, see the details')
    expect(dialog().find('h2').text()).toBe('Who watched this title?')
    expect(text(dialog().find('.tvr-figures'))).toContain('Watched 1 time')
    expect(text(dialog().find('.tvr-figures'))).toContain('Launched 2 times')
  })

  it('says it failed, then tries again without losing the keyboard', async () => {
    h.apiGet.mockRejectedValueOnce(new Error('emby_unreachable'))
    await openWindow()

    expect(text(pile())).toBe('Qui a vu ce titre ?')
    expect(dialog().find('[role="alert"]').text()).toBe(
      "Les visionnages de ce titre n'ont pas pu être lus.",
    )

    let settle
    h.apiGet.mockReturnValueOnce(new Promise(resolve => (settle = resolve)))
    await dialog().find('.tvw-retry').trigger('click')
    expect(dialog().find('[role="status"]').text()).toBe('Chargement...')
    expect(dialog().element.contains(document.activeElement)).toBe(true)

    settle(answer([]))
    await flushPromises()
    expect(text(dialog())).toContain("Personne n'a encore lancé ce titre.")
  })
})

describe('TitleViewers — the window and the keyboard', () => {
  const press = (key, options = {}) =>
    document.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, ...options }))

  it('is a named dialog that takes the focus, keeps it, and gives it back', async () => {
    await openWindow()

    const title = document.getElementById(dialog().attributes('aria-labelledby'))
    expect(title.textContent).toBe('Qui a vu ce titre ?')
    const close = dialog().find('.tvw-close').element
    const list = dialog().find('.tvw-body').element
    expect(document.activeElement).toBe(close)

    press('Tab', { shiftKey: true })
    expect(document.activeElement).toBe(list)
    press('Tab')
    expect(document.activeElement).toBe(close)

    press('Escape')
    await flushPromises()
    expect(dialog().exists()).toBe(false)
    expect(document.activeElement).toBe(pile().element)
  })

  it.each([
    ['someone', [viewer(1)]],
    ['nobody', []],
  ])('gives the focus back when closed during a new try, which then finds %s', async (_, found) => {
    h.apiGet.mockRejectedValueOnce(new Error('emby_unreachable'))
    await openWindow()
    let settle
    h.apiGet.mockReturnValueOnce(new Promise(resolve => (settle = resolve)))
    await dialog().find('.tvw-retry').trigger('click')
    press('Escape')
    await flushPromises()
    expect(document.activeElement).toBe(pile().element)

    settle(answer(found))
    await flushPromises()
    expect(document.activeElement).toBe(pile().element)
  })

  it('closes from its button and from the backdrop, and frees the page', async () => {
    await openWindow()
    expect(document.body.style.overflow).toBe('hidden')
    await dialog().find('.tvw-close').trigger('click')
    expect(dialog().exists()).toBe(false)
    expect(document.body.style.overflow).toBe('')

    await pile().trigger('click')
    await dialog().trigger('click')
    expect(dialog().exists()).toBe(true)
    await wrapper.find('.tvw').trigger('click')
    expect(dialog().exists()).toBe(false)
  })
})
