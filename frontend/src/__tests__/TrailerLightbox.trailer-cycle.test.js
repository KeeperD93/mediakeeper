/**
 * Which trailer plays: the best one, the next when YouTube refuses it here, another one when the
 * viewer asks for it, and a word when none can.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'

const h = vi.hoisted(() => ({ showToast: vi.fn() }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))

import i18n, { applyLocaleEphemeral } from '@/i18n'

const YOUTUBE = 'https://www.youtube-nocookie.com'
const video = key => ({ source: 'youtube', url: `${YOUTUBE}/embed/${key}`, key })
const [A, B] = [video('AAA'), video('BBB')]

let TrailerLightbox
let wrapper

function open(trailers) {
  wrapper = mount(TrailerLightbox, {
    props: { trailers },
    attachTo: document.body,
    global: { plugins: [i18n] },
  })
}
const frame = () => wrapper.find('iframe')
const shown = () =>
  frame().exists() &&
  frame()
    .attributes('src')
    .match(/embed\/(\w+)/)[1]
/** What the embed says to the page, as YouTube does. */
async function youtubeSays(
  news,
  { origin = YOUTUBE, source = frame().element.contentWindow } = {},
) {
  window.dispatchEvent(new MessageEvent('message', { origin, source, data: news }))
  await nextTick()
}
const REFUSED = JSON.stringify({ event: 'onError', info: 150, id: 1 })
const PLAYS = JSON.stringify({ event: 'onStateChange', info: 1, id: 1 })

beforeEach(async () => {
  await applyLocaleEphemeral('fr')
  h.showToast.mockReset()
  // What was refused is remembered at module level: each test starts anew.
  vi.resetModules()
  TrailerLightbox = (await import('@/components/portal/TrailerLightbox.vue')).default
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
})

describe('TrailerLightbox, a trailer that YouTube refuses', () => {
  it('gives way to the next one, which has its turn of a curtain', async () => {
    open([A, B])
    expect(shown()).toBe('AAA')
    await youtubeSays(REFUSED)

    expect(shown()).toBe('BBB')
    expect(wrapper.find('.pt-tlb-wait').exists()).toBe(true)
    await youtubeSays(PLAYS)
    expect(wrapper.find('.pt-tlb-wait').exists()).toBe(false)
    // The only one left: there is no other to try.
    expect(wrapper.find('.pt-tlb-alt').exists()).toBe(false)
    expect(h.showToast).not.toHaveBeenCalled()
  })

  it('says so and closes when it was the last one, this time and the next', async () => {
    open([A, B])
    await youtubeSays(REFUSED)
    await youtubeSays(REFUSED)
    const said = ['Aucune bande-annonce de ce titre ne peut être lue ici.', 'warn']
    expect(h.showToast.mock.calls).toEqual([said])
    expect(wrapper.emitted('close')).toHaveLength(1)

    wrapper.unmount()
    open([A, B])
    expect(h.showToast.mock.calls).toEqual([said, said])
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('is not offered again when the window is opened a second time', async () => {
    open([A, B])
    await youtubeSays(REFUSED)
    wrapper.unmount()

    open([A, B])
    expect(shown()).toBe('BBB')
  })

  it('listens to the embed on screen alone', async () => {
    open([A, B])
    await youtubeSays(REFUSED, { origin: 'https://example.test' })
    await youtubeSays(REFUSED, { source: window })
    await youtubeSays('not json')
    await youtubeSays('null')
    await youtubeSays({ event: 'onError' })
    expect(shown()).toBe('AAA')
  })

  it('asks for the news once the embed is loaded, under the address of the page', async () => {
    open([A])
    const { searchParams } = new URL(frame().attributes('src'))
    expect(searchParams.get('enablejsapi')).toBe('1')
    expect(searchParams.get('origin')).toBe(window.location.origin)

    const post = vi.spyOn(frame().element.contentWindow, 'postMessage').mockReturnValue()
    await frame().trigger('load')
    expect(post.mock.calls.map(([said, to]) => [JSON.parse(said), to])).toEqual([
      [{ event: 'listening', id: 1, channel: 'widget' }, YOUTUBE],
      ...['onError', 'onStateChange'].map(name => [
        { event: 'command', func: 'addEventListener', args: [name], id: 1, channel: 'widget' },
        YOUTUBE,
      ]),
    ])
  })

  it('shows the embed as it is when it stays silent', async () => {
    vi.useFakeTimers()
    open([A])
    expect(wrapper.find('.pt-tlb-wait').exists()).toBe(true)
    await vi.advanceTimersByTimeAsync(2500)
    expect(wrapper.find('.pt-tlb-wait').exists()).toBe(false)
  })
})

describe('TrailerLightbox, the others', () => {
  it('gives up on a local trailer the media server cannot send', async () => {
    open([{ source: 'emby', url: '/api/portal/trailers/emby/1' }])
    expect(wrapper.find('.pt-tlb-wait').exists()).toBe(false)
    await wrapper.get('video').trigger('error')
    expect(h.showToast).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('asks nothing of Vimeo', async () => {
    open([{ source: 'vimeo', url: 'https://player.vimeo.com/video/1' }])
    expect(frame().attributes('src')).not.toContain('enablejsapi')
    expect(wrapper.find('.pt-tlb-wait').exists()).toBe(false)
  })

  it('goes round the candidates when the viewer wants another one', async () => {
    open([A, B])
    await wrapper.get('.pt-tlb-alt').trigger('click')
    expect(shown()).toBe('BBB')
    await wrapper.get('.pt-tlb-alt').trigger('click')
    expect(shown()).toBe('AAA')
  })

  it('offers no other one when there is a single candidate', () => {
    open([A])
    expect(wrapper.find('.pt-tlb-alt').exists()).toBe(false)
  })
})
