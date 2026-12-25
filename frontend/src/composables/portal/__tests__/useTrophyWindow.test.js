/** The « Trophy unlocked! » window: which trophy it shows, when, and what keeps it waiting. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, reactive, ref } from 'vue'
import i18n from '@/i18n'
import { openWindow } from '@/__tests__/_openWindow'

const server = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn(), push: vi.fn() }))
const route = reactive({ name: 'portal-home' })
const unlocks = ref(0)
const panelOpen = ref(false)
const fetchCount = vi.fn()

vi.mock('@/composables/useApi', () => ({ useApi: () => server }))
vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ push: server.push, currentRoute: ref({ fullPath: '/portal' }) }),
}))
vi.mock('@/composables/portal/useNotifications', () => ({
  useNotifications: () => ({ unlocks, fetchCount }),
}))
vi.mock('@/composables/portal/usePortalChat', () => ({ usePortalChat: () => ({ panelOpen }) }))

import { usePortalNav } from '@/components/portal/usePortalNav'
import { useTrophyWindow } from '@/composables/portal/useTrophyWindow'

const UNLOCKS = '/api/portal/achievements/unlocks'
const PAUSE = 800
const SHOWN_FOR = 5000

const ready = ref(true)
let visibility = 'visible'
let shown
let wrapper
let topBar
// What the server still has to show. Another device takes some by calling `take`.
let due

const trophies = n => Array.from({ length: n }, (_, i) => ({ id: `test_${i + 1}` }))
const take = ids => {
  const taken = due.filter(trophy => ids.includes(trophy.id)).map(trophy => trophy.id)
  due = due.filter(trophy => !taken.includes(trophy.id))
  return taken
}

/** The bell's count comes back with what is due. */
async function count(n) {
  due = trophies(n)
  unlocks.value = n
  await nextTick()
}
async function wait(ms) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}
const card = () => shown.card.value
const asked = () => server.apiPost.mock.calls.map(([, body]) => body.achievement_ids)

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility)
  visibility = 'visible'
  route.name = 'portal-home'
  ready.value = true
  panelOpen.value = false
  unlocks.value = 0
  due = []
  fetchCount.mockReset()
  server.push.mockReset()
  server.apiGet.mockReset().mockImplementation(async () => ({ items: [...due] }))
  server.apiPost.mockReset().mockImplementation(async (_, body) => ({
    shown: take(body.achievement_ids),
  }))
  wrapper = mount({
    template: '<i />',
    setup() {
      shown = useTrophyWindow(ready)
    },
  })
  topBar = mount(
    { template: '<i />', setup: () => usePortalNav({ activeTab: '' }, vi.fn()) },
    { global: { plugins: [i18n] } },
  )
})
afterEach(() => {
  wrapper.unmount()
  topBar.unmount()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('useTrophyWindow, what it shows', () => {
  it('asks nothing while nothing is due', async () => {
    await wait(60_000)

    expect(server.apiGet).not.toHaveBeenCalled()
    expect(card()).toBeNull()
  })

  it('shows a trophy without a reload, after a breath, then goes', async () => {
    await count(1)
    await wait(PAUSE - 1)
    expect(card()).toBeNull()
    await wait(1)
    expect(server.apiGet.mock.calls).toEqual([[UNLOCKS]])
    expect(server.apiPost.mock.calls).toEqual([
      [`${UNLOCKS}/shown`, { achievement_ids: ['test_1'] }],
    ])
    expect(card()).toEqual({ trophy: { id: 'test_1' } })

    await wait(SHOWN_FOR)
    expect(card()).toBeNull()
    await wait(60_000)
    expect(asked()).toHaveLength(1)
  })

  it.each([
    [2, ['test_1', 'test_2'], null],
    [3, ['test_1', 'test_2', 'test_3'], null],
    [4, ['test_1', 'test_2', 'test_3'], 1],
    [40, ['test_1', 'test_2', 'test_3'], 37],
  ])('shows %i one after the other, then how many others past three', async (n, alone, others) => {
    await count(n)
    for (const id of alone) {
      await wait(PAUSE)
      expect(card()).toEqual({ trophy: { id } })
      await wait(SHOWN_FOR)
      expect(card()).toBeNull()
    }
    await wait(PAUSE)
    expect(card()).toEqual(others ? { others } : null)

    await wait(60_000)
    expect(card()).toBeNull()
    expect(due).toEqual([])
  })

  it('starts one by one again with the next trophies won', async () => {
    await count(4)
    await wait(4 * (PAUSE + SHOWN_FOR))

    await count(1)
    await wait(PAUSE)

    expect(card()).toEqual({ trophy: { id: 'test_1' } })
  })

  it('takes one trophy at a time: closed in the middle, the page leaves the others due', async () => {
    await count(3)
    await wait(PAUSE)

    wrapper.unmount()
    await wait(60_000)

    expect(due.map(trophy => trophy.id)).toEqual(['test_2', 'test_3'])
  })

  it('takes nothing once the page is left, even right before it was to ask', async () => {
    await count(1)
    await wait(PAUSE - 1)

    wrapper.unmount()
    await wait(60_000)

    expect(server.apiGet).not.toHaveBeenCalled()
  })

  it('leaves them to the device that has begun, and takes what is left at the next count', async () => {
    await count(40)
    // Read here just before the other one takes the first.
    server.apiPost.mockImplementationOnce(async () => ({ shown: [] }))
    await wait(PAUSE)
    expect(card()).toBeNull()
    await wait(20_000)
    // Not one call for each of the forty.
    expect(asked()).toEqual([['test_1']])

    unlocks.value = 40
    await wait(PAUSE)
    expect(card()).toEqual({ trophy: { id: 'test_1' } })
  })

  it('shows nothing when another device has shown it all, and hears of the next one', async () => {
    await count(2)
    due = []
    await wait(PAUSE)
    expect(card()).toBeNull()
    expect(server.apiPost).not.toHaveBeenCalled()

    await count(1)
    await wait(PAUSE)
    expect(card()).toEqual({ trophy: { id: 'test_1' } })
  })

  it('shows nothing it could not ask for, and asks again at the next count', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    server.apiPost.mockRejectedValueOnce(new Error('cut'))
    await count(1)
    await wait(60_000)
    expect(card()).toBeNull()
    expect(asked()).toHaveLength(1)
    expect(log).toHaveBeenCalledOnce()

    await count(1)
    await wait(PAUSE)
    expect(card()).toEqual({ trophy: { id: 'test_1' } })
  })
})

describe('useTrophyWindow, what keeps it waiting', () => {
  let close
  const setVisibility = value => {
    visibility = value
    document.dispatchEvent(new Event('visibilitychange'))
  }
  const REASONS = [
    ['the windows of the arrival', () => (ready.value = false), () => (ready.value = true)],
    ['a window over the page', () => (close = openWindow()), () => close()],
    ['the chat', () => (panelOpen.value = true), () => (panelOpen.value = false)],
    [
      'the search of a phone',
      () => topBar.vm.toggleSearchDrawer(),
      () => topBar.vm.toggleSearchDrawer(),
    ],
    ['the menu of the avatar', () => topBar.vm.toggleMenu(), () => topBar.vm.toggleMenu()],
    // Left open, they close with the bar.
    [
      'a top bar that goes',
      () => {
        topBar.vm.toggleSearchDrawer()
        topBar.vm.toggleMenu()
      },
      () => topBar.unmount(),
    ],
    ['a page nobody looks at', () => setVisibility('hidden'), () => setVisibility('visible')],
    ...['portal-rooms', 'portal-requests', 'portal-wrapped'].map(name => [
      `the page ${name}`,
      () => (route.name = name),
      () => (route.name = 'portal-home'),
    ]),
  ]

  it.each(REASONS)('takes nothing behind %s, and shows it right after', async (_, start, stop) => {
    start()
    await count(1)
    await wait(60_000)
    expect(server.apiPost).not.toHaveBeenCalled()

    stop()
    await wait(PAUSE)
    expect(card()).toEqual({ trophy: { id: 'test_1' } })
  })

  it.each(REASONS)('goes behind %s, and comes back for its whole time', async (_, start, stop) => {
    await count(1)
    await wait(PAUSE + SHOWN_FOR - 1)
    expect(card()).not.toBeNull()

    start()
    await nextTick()
    expect(card()).toBeNull()
    await wait(60_000)

    stop()
    await wait(SHOWN_FOR - 1)
    expect(card()).toEqual({ trophy: { id: 'test_1' } })
    await wait(1)
    expect(card()).toBeNull()
  })

  it('takes nothing when a window opened while the server was answering, and shows it after', async () => {
    server.apiGet.mockImplementationOnce(async () => {
      close = openWindow()
      return { items: [...due] }
    })
    await count(1)
    await wait(60_000)
    close()
    expect(server.apiPost).not.toHaveBeenCalled()

    await wait(PAUSE)
    expect(card()).toEqual({ trophy: { id: 'test_1' } })
  })

  it('takes nothing when the page was left while the server was answering', async () => {
    server.apiGet.mockImplementationOnce(async () => {
      wrapper.unmount()
      return { items: [...due] }
    })
    await count(1)
    await wait(60_000)

    expect(server.apiGet).toHaveBeenCalledOnce()
    expect(server.apiPost).not.toHaveBeenCalled()
  })

  it('stays under the pointer or the keyboard', async () => {
    await count(1)
    await wait(PAUSE)
    shown.held.value = true
    await wait(60_000)
    expect(card()).not.toBeNull()

    shown.held.value = false
    await wait(SHOWN_FOR)
    expect(card()).toBeNull()
  })

  it('does not hold the next one for a pointer that was on the one before', async () => {
    await count(2)
    await wait(PAUSE)
    shown.held.value = true
    await nextTick()
    shown.close()
    await wait(PAUSE)
    expect(card()).toEqual({ trophy: { id: 'test_2' } })
    await wait(SHOWN_FOR)
    expect(card()).toBeNull()
  })
})

describe('useTrophyWindow, around it', () => {
  it('opens the trophy on the profile', async () => {
    await count(1)
    await wait(PAUSE)

    shown.open()

    expect(server.push).toHaveBeenCalledExactlyOnceWith({
      name: 'portal-me',
      query: { open: 'trophy', trophy: 'test_1' },
    })
    expect(card()).toBeNull()
  })

  it('opens once for a second click on the card as it leaves', async () => {
    await count(1)
    await wait(PAUSE)

    shown.open()

    expect(() => shown.open()).not.toThrow()
    expect(server.push).toHaveBeenCalledOnce()
  })

  it('opens the whole wall for the others', async () => {
    await count(4)
    await wait(3 * (PAUSE + SHOWN_FOR) + PAUSE)

    shown.open()

    expect(server.push).toHaveBeenCalledExactlyOnceWith({
      name: 'portal-me',
      query: { open: 'trophy' },
    })
  })

  it('counts again as soon as the page is looked at again', () => {
    visibility = 'hidden'
    document.dispatchEvent(new Event('visibilitychange'))
    expect(fetchCount).not.toHaveBeenCalled()

    visibility = 'visible'
    document.dispatchEvent(new Event('visibilitychange'))
    expect(fetchCount).toHaveBeenCalledOnce()
  })

  it('does not count again behind a window: the badge of the open bell would come back', () => {
    const close = openWindow()
    document.dispatchEvent(new Event('visibilitychange'))
    expect(fetchCount).not.toHaveBeenCalled()
    close()
  })

  it('takes away what the browser used to remember', () => {
    localStorage.setItem('portal_shown_trophy_unlocks_v1', '["movie_buff_1"]')
    const other = mount({ template: '<i />', setup: () => void useTrophyWindow(ready) })
    expect(localStorage.getItem('portal_shown_trophy_unlocks_v1')).toBeNull()
    other.unmount()
  })
})
