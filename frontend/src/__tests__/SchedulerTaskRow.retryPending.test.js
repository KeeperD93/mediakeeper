/**
 * A task whose last run failed announces that another attempt is coming, so
 * the admin knows the row will recover on its own. A task that is switched
 * off makes no such promise: the loop skips it, so nothing will retry.
 */
import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))

import SchedulerTaskRow from '@/components/settings/SchedulerTaskRow.vue'
import { EMBY_UNAVAILABLE, TASK_CUT_SHORT } from '@/constants/scheduler'

const RETRY_KEY = 'scheduler.retryPending'
const noop = () => {}

const FAILED_TASK = {
  key: 'watchlist_scan',
  label: 'Watchlist scan',
  label_key: '',
  description: 'scheduler.watchlist_check',
  enabled: true,
  interval_sec: 3600,
  default_sec: 3600,
  last_run: null,
  last_status: 'error',
  last_error: 'TimeoutError',
  run_count: 2,
  progress: null,
}

function mountRow(task) {
  return mount(SchedulerTaskRow, {
    props: {
      task,
      schedEditValues: {},
      intervalToAmount: () => 1,
      formatSeconds: () => '1h',
      formatRunDate: () => '',
      schedStatusDot: () => 'dot-error',
      schedIsDirty: () => false,
      schedToggle: noop,
      schedSaveInterval: noop,
      schedReset: noop,
      schedRunNow: noop,
      schedOnAmountChange: noop,
      schedOnUnitChange: noop,
    },
  })
}

describe('Scheduler retry notice', () => {
  it('announces a new attempt on a failed task that is on', () => {
    const w = mountRow(FAILED_TASK)
    expect(w.text()).toContain(RETRY_KEY)
    w.unmount()
  })

  it('promises nothing soon for a run stopped because it did not end', () => {
    const w = mountRow({ ...FAILED_TASK, last_error: TASK_CUT_SHORT })
    expect(w.text()).not.toContain(RETRY_KEY)
    expect(w.text()).toContain('scheduler.cutShort')
    w.unmount()
  })

  it('stays silent on a failed task that is switched off', () => {
    const w = mountRow({ ...FAILED_TASK, enabled: false })
    expect(w.text()).not.toContain(RETRY_KEY)
    w.unmount()
  })

  it('stays silent on a task whose last run went through', () => {
    const w = mountRow({ ...FAILED_TASK, last_status: 'ok', last_error: null })
    expect(w.text()).not.toContain(RETRY_KEY)
    w.unmount()
  })
})

describe('A task that could not ask Emby anything', () => {
  it('names Emby instead of an error, and announces a new attempt', () => {
    const w = mountRow({ ...FAILED_TASK, last_error: EMBY_UNAVAILABLE })
    expect(w.text()).toContain('scheduler.embyUnavailable')
    expect(w.text()).not.toContain('scheduler.lastError')
    expect(w.text()).toContain(RETRY_KEY)
    w.unmount()
  })
})
