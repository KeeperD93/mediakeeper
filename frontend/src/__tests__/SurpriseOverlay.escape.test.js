/**
 * Escape in the "Surprise me" window closes one thing: the trailer when it plays
 * above, the window itself otherwise.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import SurpriseOverlay from '@/components/portal/SurpriseOverlay.vue'
import TrailerLightbox from '@/components/portal/TrailerLightbox.vue'

const global = { plugins: [i18n] }

async function pressEscape() {
  document.activeElement.dispatchEvent(
    new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }),
  )
  await flushPromises()
}

describe('SurpriseOverlay — Escape', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('[]')),
    )
  })
  afterEach(() => vi.unstubAllGlobals())

  it('closes the trailer first, then the window, once each', async () => {
    const overlay = mount(SurpriseOverlay, { global, attachTo: document.body })
    await flushPromises()
    const trailer = mount(TrailerLightbox, {
      global,
      attachTo: document.body,
      props: { trailers: [{ source: 'emby', url: '/api/portal/trailers/emby/1' }] },
    })
    await flushPromises()

    await pressEscape()
    expect(trailer.emitted('close')).toHaveLength(1)
    expect(overlay.emitted('close')).toBeUndefined()
    trailer.unmount()

    await pressEscape()
    expect(overlay.emitted('close')).toHaveLength(1)
    overlay.unmount()
  })
})
