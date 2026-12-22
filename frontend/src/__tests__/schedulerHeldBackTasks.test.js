/**
 * On a test instance, a task that acts outside it never starts on its own: its
 * row says so, and launching it by hand asks first.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const h = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiFetch: vi.fn(),
  confirm: vi.fn(),
  showToast: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: h.apiGet, apiFetch: h.apiFetch }),
  resolveApiError: (code, fallback) => `message:${code || fallback}`,
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => h.confirm }))
vi.mock('@/utils/datetime', () => ({ localizedDateTime: () => 'date' }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))

import SchedulerTaskRow from '@/components/settings/SchedulerTaskRow.vue'
import SchedulerTaskRowMenu from '@/components/settings/SchedulerTaskRowMenu.vue'
import { useParamsScheduler } from '@/composables/useParamsScheduler'
import { TOAST_TYPE } from '@/constants/toast'

const RUN_URL = '/api/scheduler/tasks/expire_users/run'

const TASK = {
  key: 'expire_users',
  label: 'Expire user accounts',
  label_key: '',
  description: 'scheduler.expire_users',
  enabled: true,
  held_back: true,
  interval_sec: 3600,
  default_sec: 3600,
  last_run: null,
  last_status: 'error',
  last_error: 'TimeoutError',
  run_count: 2,
  progress: null,
}

const scheduler = useParamsScheduler()

async function load(task) {
  h.apiGet.mockResolvedValueOnce([task])
  await scheduler.loadSched()
  return scheduler.schedTasks.value[0]
}

const mountRow = task => mount(SchedulerTaskRow, { props: { task, ...scheduler } })

beforeEach(() => {
  vi.useFakeTimers()
  vi.clearAllMocks()
  h.apiFetch.mockResolvedValue({ json: async () => ({ success: true }) })
})
afterEach(() => vi.useRealTimers())

describe('the row of a held back task', () => {
  it('shows it off and locked, with the reason', async () => {
    const row = mountRow(await load(TASK))
    const toggle = row.find('.str-toggle input').element

    expect([toggle.checked, toggle.disabled]).toEqual([false, true])
    expect(row.find('.str-interval-amount').element.disabled).toBe(true)
    expect(row.find('.str-interval-unit').element.disabled).toBe(true)
    expect(row.find('.str-run-btn').element.disabled).toBe(false)
    expect(row.find('.str-dot').classes()).toContain('dot-off')
    expect(row.text()).toContain('scheduler.heldBack')
    expect(row.text()).not.toContain('scheduler.retryPending')
    row.unmount()
  })

  it('changes nothing for any other task', async () => {
    const row = mountRow(await load({ ...TASK, held_back: false }))
    const toggle = row.find('.str-toggle input').element

    expect([toggle.checked, toggle.disabled]).toEqual([true, false])
    expect(row.find('.str-interval-amount').element.disabled).toBe(false)
    expect(row.text()).not.toContain('scheduler.heldBack')
    expect(row.text()).toContain('scheduler.retryPending')
    row.unmount()
  })
})

describe('the menu of a row', () => {
  async function openMenu(task) {
    const menu = mount(SchedulerTaskRowMenu, {
      props: { task, formatSeconds: () => '1h' },
      attachTo: document.body,
    })
    await flushPromises()
    return { menu, reset: menu.get('.strm-action-btn') }
  }

  it('does not reset the settings of a held back task, and takes the focus itself', async () => {
    const { menu, reset } = await openMenu(TASK)
    await reset.trigger('click')

    expect(menu.emitted('reset')).toBeUndefined()
    expect(reset.attributes('title')).toBe('scheduler.heldBack')
    expect(document.activeElement).toBe(menu.element)
    menu.unmount()
  })

  it('resets those of any other task', async () => {
    const { menu, reset } = await openMenu({ ...TASK, held_back: false })
    expect(document.activeElement).toBe(reset.element)
    await reset.trigger('click')

    expect(menu.emitted('reset')).toHaveLength(1)
    menu.unmount()
  })
})

describe('launching a task by hand', () => {
  it('sends nothing when the administrator declines', async () => {
    h.confirm.mockResolvedValueOnce(false)
    const task = await load(TASK)
    await scheduler.schedRunNow(task)

    expect(h.confirm).toHaveBeenCalledOnce()
    expect(h.apiFetch).not.toHaveBeenCalled()
    expect(task._running).toBe(false)
  })

  it('says it was confirmed when the administrator accepts', async () => {
    h.confirm.mockResolvedValueOnce(true)
    await scheduler.schedRunNow(await load(TASK))

    expect(h.apiFetch).toHaveBeenCalledWith(RUN_URL, {
      method: 'POST',
      body: JSON.stringify({ confirmed: true }),
    })
  })

  it('asks nothing for any other task', async () => {
    await scheduler.schedRunNow(await load({ ...TASK, held_back: false }))

    expect(h.confirm).not.toHaveBeenCalled()
    expect(h.apiFetch).toHaveBeenCalledWith(RUN_URL, { method: 'POST' })
  })

  it('says why the server refused', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    h.apiFetch.mockRejectedValueOnce(new Error('task_run_unconfirmed'))
    await scheduler.schedRunNow(await load({ ...TASK, held_back: false }))

    expect(h.showToast).toHaveBeenCalledWith('message:task_run_unconfirmed', TOAST_TYPE.ERR)
    consoleError.mockRestore()
  })
})
