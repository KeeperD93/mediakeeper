/** Emby away: the page said "ok" for every task, and nothing anywhere that Emby was missing. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { defineAsyncComponent, h, KeepAlive, nextTick, ref } from 'vue'

const ofEmby = vi.hoisted(() => vi.fn())
vi.mock('@/i18n', () => ({ default: { global: { t: key => key } }, getLocale: () => 'en' }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key, te: () => false }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({
    apiGet: async url => (url === '/api/scheduler/media-server' ? ofEmby() : { items: [] }),
    apiFetch: vi.fn(),
  }),
  resolveApiError: () => '',
}))

import SchedulerTab from '@/components/settings/ParamsSchedulerTab.vue'

const A_MINUTE = 60_000
const shown = ref(true)
let wrapper

/** The tab as SettingsView shows it: loaded apart, and kept alive. */
async function open() {
  shown.value = true
  const Tab = defineAsyncComponent(() => Promise.resolve(SchedulerTab))
  wrapper = mount({
    render: () => h(KeepAlive, null, [shown.value ? h(Tab) : h('p', 'another tab')]),
  })
  await flushPromises()
}

const notice = () => wrapper.find('[role="status"]').text()

beforeEach(() => {
  vi.useFakeTimers()
  ofEmby.mockReset()
})
afterEach(() => {
  wrapper?.unmount()
  vi.useRealTimers()
})

describe('SchedulerEmbyNotice', () => {
  it.each([
    ['error', 'scheduler.embyAway.noAnswer'],
    ['http_401', 'scheduler.embyAway.keyRefused'],
    ['http_403', 'scheduler.embyAway.keyRefused'],
    ['http_500', 'scheduler.embyAway.error'],
  ])('says why Emby is away: %s', async (status, sentence) => {
    ofEmby.mockResolvedValue({ away: true, status })
    await open()
    expect(notice()).toContain(sentence)
  })

  it.each(['ok', 'not_configured', 'misconfigured'])('says nothing when it is %s', async status => {
    ofEmby.mockResolvedValue({ away: false, status })
    await open()
    expect(notice()).toBe('')
  })

  it('says nothing of Emby when MediaKeeper itself does not answer', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    ofEmby.mockRejectedValue(new Error('down'))
    await open()
    expect(notice()).toBe('')
  })

  it('follows its return, and asks nothing once the tab is left', async () => {
    ofEmby.mockResolvedValue({ away: true, status: 'error' })
    await open()
    expect(notice()).not.toBe('')
    ofEmby.mockResolvedValue({ away: false, status: 'ok' })
    await vi.advanceTimersByTimeAsync(A_MINUTE)
    expect(notice()).toBe('')

    shown.value = false
    await nextTick()
    const asked = ofEmby.mock.calls.length
    await vi.advanceTimersByTimeAsync(5 * A_MINUTE)
    expect(ofEmby).toHaveBeenCalledTimes(asked)

    ofEmby.mockResolvedValue({ away: true, status: 'http_401' })
    shown.value = true
    await flushPromises()
    expect(notice()).toContain('scheduler.embyAway.keyRefused')
  })
})
