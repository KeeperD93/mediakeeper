/**
 * Covers one "Continue watching" card on My profile: it shows the image the
 * server resolved from Emby (never a poster guessed client-side), says which
 * episode is being resumed, draws how far the viewer is into it, and opens the
 * title in Emby without ever rendering an unsafe link.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'

vi.mock('vue-i18n', async () => {
  const { ref } = await vi.importActual('vue')
  return {
    useI18n: () => ({
      t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key),
      locale: ref('fr'),
    }),
  }
})

import ContinueWatchingRow from '@/components/portal/profile/ContinueWatchingRow.vue'

function mountRow(...items) {
  return mount(ContinueWatchingRow, {
    props: {
      items: items.map((item, i) => ({
        id: i + 1,
        emby_item_id: `EMBY-${i + 1}`,
        title: 'Test Movie',
        image_url: '/api/emby/image/EMBY-1?type=Thumb',
        ...item,
      })),
    },
  })
}

describe('ContinueWatchingRow', () => {
  beforeEach(() => {
    // jsdom has no ResizeObserver; useCarouselArrows observes the track.
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
  })
  afterEach(() => vi.unstubAllGlobals())

  it('shows nothing at all when there is nothing to resume', () => {
    const w = mountRow()
    expect(w.find('section').exists()).toBe(false)
    w.unmount()
  })

  it('shows the image the server resolved, not the poster', () => {
    const w = mountRow({
      image_url: '/api/emby/image/EMBY-1?type=Thumb',
      poster_url: '/api/emby/image/EMBY-1?type=Primary',
      backdrop: '/api/emby/image/EMBY-1?type=Backdrop',
    })
    expect(w.get('img.dp-cw-img').attributes('src')).toBe('/api/emby/image/EMBY-1?type=Thumb')
    w.unmount()
  })

  it('names the episode being resumed, with its title', () => {
    const w = mountRow({
      title: 'Test Series',
      season_number: 2,
      episode_number: 2,
      episode_title: 'The Test Episode',
    })
    const label = w.get('.dp-cw-ep').text()
    expect(label).toContain('portal.continueWatching.episodeWithTitle')
    expect(label).toContain('"season":2')
    expect(label).toContain('"episode":2')
    expect(label).toContain('The Test Episode')
    w.unmount()
  })

  it('names the episode even when Emby gives it no title', () => {
    const w = mountRow({ season_number: 1, episode_number: 5, episode_title: '' })
    expect(w.get('.dp-cw-ep').text()).toContain('portal.continueWatching.episode:')
    w.unmount()
  })

  it('falls back to the episode title alone when there is no numbering', () => {
    const w = mountRow({ episode_title: 'A Test Special' })
    expect(w.get('.dp-cw-ep').text()).toBe('A Test Special')
    w.unmount()
  })

  it('says nothing about an episode for a film', () => {
    const w = mountRow({ title: 'Test Movie' })
    expect(w.find('.dp-cw-ep').exists()).toBe(false)
    w.unmount()
  })

  it('draws how far the viewer is into the item', () => {
    const w = mountRow({ progress_percent: 42 })
    const bar = w.get('.dp-cw-progress')
    expect(bar.attributes('role')).toBe('progressbar')
    expect(bar.attributes('aria-valuenow')).toBe('42')
    expect(bar.attributes('aria-label')).toContain('"n":42')
    expect(w.get('.dp-cw-progress-fill').attributes('style')).toContain('width: 42%')
    w.unmount()
  })

  it('draws no bar on a title that has not been started', () => {
    const w = mountRow({ progress_percent: 0 })
    expect(w.find('.dp-cw-progress').exists()).toBe(false)
    w.unmount()
  })

  it('opens the title in Emby in a new tab', () => {
    const w = mountRow({ emby_url: 'http://emby.invalid/item' })
    const card = w.get('a.dp-cw-card')
    expect(card.attributes('href')).toBe('http://emby.invalid/item')
    expect(card.attributes('target')).toBe('_blank')
    expect(card.attributes('rel')).toBe('noopener noreferrer')
    w.unmount()
  })

  it('never renders an unsafe link', () => {
    const w = mountRow({ emby_url: 'javascript:alert(1)' })
    expect(w.get('a.dp-cw-card').attributes('href')).toBe('#')
    w.unmount()
  })
})
