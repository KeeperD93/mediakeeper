/** The Health page says when the last scan did not finish: what it shows is older than it looks. */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const apiGet = vi.fn()
const apiPost = vi.fn()
vi.mock('@/composables/useApi', async original => ({
  ...(await original()),
  useApi: () => ({ apiGet, apiPost }),
}))
vi.mock('@/composables/useTabSync', async () => {
  const { ref } = await import('vue')
  return { useTabSync: () => ref('health') }
})

import i18n from '@/i18n'
import HealthCheckView from '@/views/HealthCheckView.vue'

let status
let page

async function open() {
  page = mount(HealthCheckView, {
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t },
      stubs: { HealthCheckConfig: true, HealthCheckIssueOverlay: true },
    },
  })
  await flushPromises()
}
const told = () => page.findAll('[role="alert"]').map(notice => notice.text())
const inWords = code => i18n.global.t(`healthCheck.scanErrors.${code}`)

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  apiPost.mockResolvedValue({})
  apiGet.mockImplementation(async url => {
    if (url.endsWith('/status')) return status
    return url.endsWith('/summary') ? { score: 90, total_issues: 0 } : { items: [], total: 0 }
  })
})
afterEach(() => {
  page.unmount()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it.each(['scan_failed', 'no_source'])(
  'the page opened after a scan says why it gave up: %s',
  async code => {
    status = { running: false, error: code }
    await open()
    expect(inWords(code)).not.toContain('scanErrors')
    expect(told()).toEqual([inWords(code)])
  },
)

it('nothing is said of a scan that read everything', async () => {
  status = { running: false, error: null }
  await open()
  expect(told()).toEqual([])
})

it('the notice leaves while another scan runs, and comes back if it fails too', async () => {
  status = { running: false, error: 'scan_failed' }
  await open()
  status = { running: true, progress: 1, total: 9, error: null }
  await page.find('.hc-scan-btn').trigger('click')
  await flushPromises()
  expect(told()).toEqual([])

  status = { running: false, error: 'scan_failed' }
  await vi.advanceTimersByTimeAsync(2000)
  await flushPromises()
  expect(told()).toEqual([inWords('scan_failed')])
})
