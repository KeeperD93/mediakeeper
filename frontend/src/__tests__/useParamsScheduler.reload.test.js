/**
 * Scheduler tab: back on the tab, an interval changed elsewhere shows up, but never over
 * what the admin is editing.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ apiGet: vi.fn(), apiFetch: vi.fn() }))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiFetch: h.apiFetch, apiGet: h.apiGet }),
  resolveApiError: () => '',
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('@/utils/datetime', () => ({ localizedDateTime: () => 'date' }))

import { useParamsScheduler } from '@/composables/useParamsScheduler'

const scheduler = useParamsScheduler()
const KEY = 'test-task'
const load = async seconds => {
  h.apiGet.mockResolvedValueOnce([{ key: KEY, enabled: true, interval_sec: seconds }])
  await scheduler.loadSched()
  return scheduler.schedEditValues[KEY]
}

describe('loadSched', () => {
  beforeEach(() => {
    delete scheduler.schedEditValues[KEY]
  })

  it('follows an interval changed elsewhere', async () => {
    await load(3600)
    expect(await load(7200)).toEqual({ unit: 'h', amount: 2, savedSec: 7200 })
  })

  it('leaves a value being typed', async () => {
    await load(3600)
    scheduler.schedOnAmountChange(KEY, 5)
    expect(await load(7200)).toEqual({ unit: 'h', amount: 5, savedSec: 3600 })
  })

  it('leaves the unit the admin picked when nothing changed', async () => {
    await load(3600)
    scheduler.schedOnUnitChange(KEY, 'm')
    expect(await load(3600)).toEqual({ unit: 'm', amount: 60, savedSec: 3600 })
  })
})

describe('a task launched by hand', () => {
  const asked = {
    key: KEY,
    enabled: true,
    interval_sec: 3600,
    last_status: 'ok',
    run_requested: true,
  }
  const running = {
    ...asked,
    run_requested: false,
    last_status: 'running',
    progress: { current: 4, total: 18 },
  }
  const taken = { ...asked, run_requested: false }
  let answers

  beforeEach(() => {
    vi.useFakeTimers()
    h.apiFetch.mockResolvedValue({ json: async () => ({ success: true }) })
    h.apiGet.mockImplementation(async url => {
      if (!url.endsWith('/tasks')) return { items: [] }
      return [answers.length > 1 ? answers.shift() : answers[0]]
    })
  })
  afterEach(() => {
    scheduler.stopPolling()
    vi.useRealTimers()
  })

  async function untilShown() {
    for (let turn = 0; turn < 40 && !scheduler.schedTasks.value[0].progress; turn++)
      await vi.advanceTimersByTimeAsync(500)
    return scheduler.schedTasks.value[0].progress
  }

  it('is followed while the scheduler has not taken it yet', async () => {
    // Shown, asked for, waited for during five turns, seen on its way, over.
    answers = [taken, ...Array(5).fill(asked), running, taken]
    scheduler.resumePolling()
    await vi.advanceTimersByTimeAsync(0)
    scheduler.schedRunNow(scheduler.schedTasks.value[0])
    await vi.advanceTimersByTimeAsync(8_000)
    expect(scheduler.schedTasks.value[0]._running).toBe(true)

    expect(await untilShown()).toEqual({ current: 4, total: 18 })
  })

  it('is not lost between the turn that takes it and its first step, and not followed closely for ever', async () => {
    answers = [taken, asked, taken, running, taken]
    scheduler.resumePolling()
    await vi.advanceTimersByTimeAsync(0)
    scheduler.schedRunNow(scheduler.schedTasks.value[0])
    expect(await untilShown()).toEqual({ current: 4, total: 18 })

    await vi.advanceTimersByTimeAsync(10_000)
    const asks = () => h.apiGet.mock.calls.filter(([url]) => url.endsWith('/tasks')).length
    const before = asks()
    await vi.advanceTimersByTimeAsync(30_000)
    expect(asks()).toBe(before + 2)
  })
})
