/**
 * The polls in both views of the digest: their place, the new version that makes way for
 * them, and the votes read again while the window is open, and no longer.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { aPoll, mountInFrench } from '@/__tests__/pollFixtures'
import DigestCompact from '../DigestCompact.vue'
import DigestFull from '../DigestFull.vue'
import DigestReleaseLine from '../DigestReleaseLine.vue'

const polls = ref([])
const refresh = vi.fn()
vi.mock('@/composables/portal/usePolls', () => ({ usePolls: () => ({ polls, refresh }) }))
const guard = { noteMove: vi.fn(), notePress: vi.fn(), dropEarly: vi.fn() }
vi.mock('@/composables/portal/useSettledChoices', () => ({ useSettledChoices: () => guard }))

const release = {
  version: '1.2.3',
  date: '2026-11-13',
  is_new: true,
  categories: { Added: ['One'] },
}
const digest = changes => ({
  date: '2026-11-13',
  me: null,
  news: [],
  release,
  xp_boosts: [],
  ...changes,
})
const news = [
  { id: 1, title: 'Test news', content: 'Text', type: 'announcement', created_at: null },
]

let wrapper
const shown = (view, changes) => {
  wrapper = mountInFrench(view, {
    props: { digest: digest(changes) },
    global: { stubs: { PollCard: true } },
  })
}
beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  refresh.mockClear()
  Object.values(guard).forEach(listener => listener.mockClear())
  polls.value = [aPoll({ id: 1 }), aPoll({ id: 2 })]
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe.each([
  ['full', DigestFull, '.dd-release'],
  ['compact', DigestCompact, '.dd-release'],
])('the %s view', (_name, view, card) => {
  it('shows a card for each poll, between the news and the figures of the day', () => {
    shown(view, { news, streak: 2, tickets_open: 0 })
    expect(wrapper.findAll('poll-card-stub')).toHaveLength(2)
    const text = wrapper.html()
    expect(text.indexOf('Test news')).toBeLessThan(text.indexOf('poll-card-stub'))
    expect(text.indexOf('poll-card-stub')).toBeLessThan(text.search(/class="ddc?-stats"/))
  })

  it('puts the new version on a line above them, and gives it its card back without them', async () => {
    shown(view)
    expect(wrapper.find(card).exists()).toBe(false)
    const line = wrapper.getComponent(DigestReleaseLine)
    await line.get('button').trigger('click')
    expect(line.text()).toContain('One')
    expect(wrapper.emitted('open-release')).toHaveLength(1)
    await line.get('button').trigger('click')
    expect(line.text()).not.toContain('One')
    expect(wrapper.emitted('open-release')).toHaveLength(1)
    wrapper.unmount()

    polls.value = []
    shown(view)
    expect(wrapper.find(card).exists()).toBe(true)
    expect(wrapper.find('poll-card-stub').exists()).toBe(false)
  })

  it('has every press on its polls go by the guard of accidental votes', async () => {
    shown(view)
    const poll = wrapper.findAllComponents({ name: 'PollCard' })[1]
    await poll.trigger('pointerdown')
    await poll.trigger('keydown')
    expect(guard.notePress).toHaveBeenCalledTimes(2)
    await poll.trigger('click')
    expect(guard.dropEarly).toHaveBeenCalledOnce()
    expect(guard.noteMove).not.toHaveBeenCalled()
    poll.vm.$emit('choices')
    expect(guard.noteMove).toHaveBeenCalledOnce()
  })

  it('reads the votes again twice a minute, until the window closes', () => {
    shown(view)
    vi.advanceTimersByTime(60_000)
    expect(refresh).toHaveBeenCalledTimes(2)
    wrapper.unmount()
    vi.advanceTimersByTime(60_000)
    expect(refresh).toHaveBeenCalledTimes(2)
  })
})
