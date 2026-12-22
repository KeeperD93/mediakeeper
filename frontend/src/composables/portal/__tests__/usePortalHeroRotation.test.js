/**
 * usePortalHeroRotation — the home banner's rotation, and what a trailer
 * does to it.
 *
 * A manual jump refreshes the anti-skip sentinel, so the tick that follows
 * schedules the next advance as a delayed timer rather than running it. That
 * timer used to fire even once the reader had opened a trailer: on the last
 * item the banner wrapped back to the first one mid-watch.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, defineComponent, h, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'

import { usePortalHeroRotation } from '@/composables/portal/usePortalHeroRotation'
import { openWindow } from '@/__tests__/_openWindow'

const HERO_MIN_INTERVAL_MS = 10000

function stubMatchMedia(matches) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({
      matches,
      media: '(prefers-reduced-motion: reduce)',
      addEventListener: () => {},
      removeEventListener: () => {},
    })),
  )
}

function makeHost(items) {
  const captured = {}
  const Host = defineComponent({
    setup() {
      captured.api = usePortalHeroRotation(computed(() => items.value))
      return () => h('span', String(captured.api.heroIndex.value))
    },
  })
  const wrapper = mount(Host)
  return { wrapper, api: captured.api }
}

describe('usePortalHeroRotation', () => {
  let items

  beforeEach(() => {
    vi.useFakeTimers()
    stubMatchMedia(false)
    items = ref([{ tmdb_id: 1 }, { tmdb_id: 2 }, { tmdb_id: 3 }])
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('advances one item per interval', () => {
    const { api } = makeHost(items)
    api.startHeroRotation()

    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS)
    expect(api.heroIndex.value).toBe(1)

    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS)
    expect(api.heroIndex.value).toBe(2)
  })

  it('stays put while a trailer is open', () => {
    const { api } = makeHost(items)
    api.startHeroRotation()
    api.heroPaused.value = true

    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 3)

    expect(api.heroIndex.value).toBe(0)
  })

  it('does not wrap to the first item when a trailer opens after a manual jump', () => {
    const { api } = makeHost(items)
    api.startHeroRotation()

    // Reader jumps to the last item, then opens its trailer a moment later.
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS / 2)
    api.gotoHero(2)
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS / 2)
    api.heroPaused.value = true

    // The advance the tick had queued lands here.
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS)

    expect(api.heroIndex.value).toBe(2)
  })

  it('resumes on the tick that follows the trailer closing', async () => {
    const { api } = makeHost(items)
    api.startHeroRotation()
    api.heroPaused.value = true
    // Two ticks pass with the trailer open: the banner holds its item.
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 2)
    expect(api.heroIndex.value).toBe(0)

    api.heroPaused.value = false
    await nextTick()
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS)

    expect(api.heroIndex.value).toBe(1)
  })

  it('keeps rotating after the banner briefly drops to a single item', () => {
    const { api } = makeHost(items)
    api.startHeroRotation()

    // A queued advance is pending when a refresh shrinks the banner...
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS / 2)
    api.gotoHero(1)
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS / 2)
    items.value = [{ tmdb_id: 2 }]
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS)

    // ...and the next load brings the other items back.
    items.value = [{ tmdb_id: 1 }, { tmdb_id: 2 }, { tmdb_id: 3 }]
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 2)

    expect(api.heroIndex.value).not.toBe(1)
  })

  it('never advances a single-item banner', () => {
    items.value = [{ tmdb_id: 1 }]
    const { api } = makeHost(items)
    api.startHeroRotation()

    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 3)

    expect(api.heroIndex.value).toBe(0)
  })

  it('does not rotate when the device asks for reduced motion', () => {
    stubMatchMedia(true)
    const { api } = makeHost(items)
    api.startHeroRotation()

    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 3)

    expect(api.heroIndex.value).toBe(0)
  })

  it('holds no timer behind a window, then starts a full turn once it is closed', async () => {
    const { api } = makeHost(items)
    api.startHeroRotation()
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS / 2)

    const close = openWindow()
    await nextTick()
    expect(vi.getTimerCount()).toBe(0)
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 3)
    expect(api.heroIndex.value).toBe(0)

    close()
    await nextTick()
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS - 1)
    expect(api.heroIndex.value).toBe(0)
    vi.advanceTimersByTime(1)
    expect(api.heroIndex.value).toBe(1)
  })

  it('waits for the window to close when the banner loads behind it', async () => {
    const { api } = makeHost(items)
    const close = openWindow()
    api.startHeroRotation()
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 2)
    expect(api.heroIndex.value).toBe(0)

    close()
    await nextTick()
    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS)
    expect(api.heroIndex.value).toBe(1)
  })

  it('stops the rotation when the page is left', () => {
    const { wrapper, api } = makeHost(items)
    api.startHeroRotation()
    wrapper.unmount()

    vi.advanceTimersByTime(HERO_MIN_INTERVAL_MS * 3)

    expect(api.heroIndex.value).toBe(0)
  })
})
