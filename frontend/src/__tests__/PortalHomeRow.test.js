/**
 * A row of the Portal home is built when it comes within a screen of the
 * viewport, never before — that is the one loading cost of the home a careful
 * measurement finds. Until then it shows the frame that holds its exact place,
 * and a row the server answered with nothing shows neither.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'

import PortalHomeRow from '@/components/portal/PortalHomeRow.vue'

const ITEMS = [
  { id: 1, tmdb_id: 1, title: 'Test Movie', year: '2024' },
  { id: 2, tmdb_id: 2, title: 'Other Movie', year: '2024' },
]

/** Stands in for the browser's observer and hands the callback back to us. */
function stubObserver() {
  const calls = { observed: [], disconnects: 0, options: null }
  let fire = null
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(cb, options) {
        fire = cb
        calls.options = options
      }
      observe(node) {
        calls.observed.push(node)
      }
      disconnect() {
        calls.disconnects += 1
      }
    },
  )
  return { calls, comeIntoView: () => fire([{ isIntersecting: true }]) }
}

const mountRow = (props = {}) =>
  mount(PortalHomeRow, {
    props: { title: 'Test row', items: ITEMS, answered: true, ...props },
    global: { stubs: { MediaCarousel: true } },
  })

describe('PortalHomeRow', () => {
  beforeEach(() => {
    // jsdom has neither, and MediaCarousel's arrows reach for ResizeObserver.
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
  })
  afterEach(() => vi.unstubAllGlobals())

  it('holds its place instead of building the row that is still far below', async () => {
    stubObserver()
    const w = mountRow()
    await nextTick()

    expect(w.find('.pt-rowskel').exists()).toBe(true)
    expect(w.findComponent({ name: 'MediaCarousel' }).exists()).toBe(false)
    w.unmount()
  })

  it('watches the frame that holds the place, a screen ahead', async () => {
    const { calls } = stubObserver()
    const w = mountRow()
    await nextTick()

    expect(calls.observed).toHaveLength(1)
    expect(calls.observed[0]).toBe(w.find('.pt-rowskel').element)
    expect(calls.options.rootMargin).toBe('100% 0px')
    w.unmount()
  })

  it('builds the row once it comes into view, and stops watching', async () => {
    const { calls, comeIntoView } = stubObserver()
    const w = mountRow()
    await nextTick()

    comeIntoView()
    await nextTick()

    expect(w.findComponent({ name: 'MediaCarousel' }).exists()).toBe(true)
    expect(w.find('.pt-rowskel').exists()).toBe(false)
    expect(calls.disconnects).toBeGreaterThan(0)
    w.unmount()
  })

  it('keeps holding the place while the titles are still on their way', () => {
    stubObserver()
    const w = mountRow({ items: [], answered: false })

    expect(w.find('.pt-rowskel').exists()).toBe(true)
    w.unmount()
  })

  it('gives the place up once the server has answered with nothing', () => {
    stubObserver()
    const w = mountRow({ items: [], answered: true })

    expect(w.find('.pt-rowskel').exists()).toBe(false)
    expect(w.findComponent({ name: 'MediaCarousel' }).exists()).toBe(false)
    w.unmount()
  })

  it('builds the row at once where the browser has no observer', () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    const w = mountRow()

    expect(w.findComponent({ name: 'MediaCarousel' }).exists()).toBe(true)
    w.unmount()
  })

  it('passes the row its own titles, capped at twenty', async () => {
    const { comeIntoView } = stubObserver()
    const many = Array.from({ length: 25 }, (_, i) => ({ id: i + 1, title: `Test Movie ${i + 1}` }))
    const w = mountRow({ items: many })
    await nextTick()

    comeIntoView()
    await nextTick()

    const carousel = w.findComponent({ name: 'MediaCarousel' })
    expect(carousel.props('items')).toHaveLength(20)
    expect(carousel.props('title')).toBe('Test row')
    w.unmount()
  })
})
