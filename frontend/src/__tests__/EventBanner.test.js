/** The strip that announces the member's next movie nights, half a minute at a time. */
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'

const { events, fetchAll } = vi.hoisted(() => ({ events: { value: null }, fetchAll: vi.fn() }))
vi.mock('@/composables/portal/useRooms', () => ({
  useRooms: () => ({ events: events.value, fetchAll }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ user_id: 2 }) }),
}))

import EventBanner from '@/components/portal/EventBanner.vue'
import { useFocusTrap } from '@/composables/useFocusTrap'
import i18n from '@/i18n'

const evening = (id, days) => ({
  id,
  title: `Test Movie ${id}`,
  status: 'scheduled',
  scheduled_at: new Date(Date.now() + days * 86_400_000).toISOString(),
  invitations: [{ user_id: 2, username: 'Bob', status: 'accepted' }],
})
const shown = () => banner.findAll('.pt-evb-title').map(title => title.text())[0]
const isStill = () => banner.get('.pt-evb').classes('pt-evb--still')
const pass = ms => vi.advanceTimersByTimeAsync(ms)

let banner
let openWindow
async function mountBanner() {
  const global = { plugins: [i18n], mocks: { $t: i18n.global.t } }
  banner = mount(EventBanner, { global })
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  fetchAll.mockReset()
  events.value = ref([evening(1, 1), evening(2, 2)])
  openWindow = ref(false)
  mount({
    template: '<div ref="box"><button /></div>',
    setup() {
      const box = ref(null)
      useFocusTrap({ active: openWindow, containerRef: box })
      return { box }
    },
  })
})
afterEach(async () => {
  openWindow.value = false
  await nextTick()
  banner.unmount()
  vi.useRealTimers()
})

describe('EventBanner', () => {
  it('announces the evenings one after the other', async () => {
    await mountBanner()
    expect(shown()).toBe('Test Movie 1')
    await pass(31_000)
    expect(shown()).toBeUndefined()
    await pass(5 * 60_000)
    expect(shown()).toBe('Test Movie 2')
  })

  it('skips none of them when they come with the first answer of the server', async () => {
    const evenings = events.value.value
    events.value.value = []
    fetchAll.mockImplementation(async () => (events.value.value = evenings))
    await mountBanner()
    expect(shown()).toBe('Test Movie 1')
    await pass(30_000 + 5 * 60_000)
    expect(shown()).toBe('Test Movie 2')
  })

  it('stops behind a window, and keeps the time it had left for later', async () => {
    await mountBanner()
    await pass(20_000)
    openWindow.value = true
    await nextTick()
    expect(isStill()).toBe(true)
    await pass(10 * 60_000)
    expect(shown()).toBe('Test Movie 1')

    openWindow.value = false
    await nextTick()
    expect(isStill()).toBe(false)
    await pass(9_000)
    expect(shown()).toBe('Test Movie 1')
    await pass(2_000)
    expect(shown()).toBeUndefined()
  })

  it('starts counting only once the window over it is closed', async () => {
    openWindow.value = true
    await nextTick()
    await mountBanner()
    await pass(60_000)
    expect(shown()).toBe('Test Movie 1')

    openWindow.value = false
    await pass(31_000)
    expect(shown()).toBeUndefined()
  })

  it('comes back for a new evening once there was none left', async () => {
    await mountBanner()
    events.value.value = []
    await pass(6 * 60_000)
    expect(shown()).toBeUndefined()

    events.value.value = [evening(3, 3)]
    await nextTick()
    expect(shown()).toBe('Test Movie 3')
  })

  it('leaves nothing running once the page is gone', async () => {
    await mountBanner()
    banner.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
