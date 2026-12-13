/**
 * Portal admin → Configuration → Maintenance → pause days: the periods the server
 * holds are listed with their origin, a declaration sends its two days, a removal
 * asks first and sends the day the period starts on, and a refusal is worded.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const listPauses = vi.fn()
const addPause = vi.fn()
const removePause = vi.fn()
const confirm = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/portal/useStreakPauses', () => ({
  useStreakPauses: () => ({ listPauses, addPause, removePause }),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useApi', () => ({
  resolveScopedError: (scope, code) => `${scope}.${code}`,
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/utils/datetime', () => ({ localizedDate: value => value.toISOString().slice(0, 10) }))

import MaintenanceStreakPauses from '@/components/portal/admin/settings/panels/MaintenanceStreakPauses.vue'
import { TOAST_TYPE } from '@/constants/toast'

const ERROR_SCOPE = 'portal.admin.settings.streakPauses.errors'
const DECLARED = { start: '2026-12-05', end: '2026-12-11', origin: 'manual' }
const DETECTED = { start: '2026-11-20', end: '2026-11-20', origin: 'auto' }

async function loaded(pauses = [DECLARED, DETECTED]) {
  listPauses.mockResolvedValue(pauses)
  const wrapper = mount(MaintenanceStreakPauses)
  await flushPromises()
  return wrapper
}

async function declare(wrapper, start, end) {
  const dates = wrapper.findAll('input[type="date"]')
  await dates[0].setValue(start)
  await dates[1].setValue(end)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

describe('MaintenanceStreakPauses', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    addPause.mockResolvedValue([DECLARED])
    removePause.mockResolvedValue([])
    confirm.mockResolvedValue(true)
  })

  it('lists the periods the server holds, each with its origin', async () => {
    const wrapper = await loaded()
    const rows = wrapper.findAll('.set-pause-item')

    expect(rows).toHaveLength(2)
    expect(rows[0].text()).toContain('portal.admin.settings.streakPauses.range')
    expect(rows[0].text()).toContain('portal.admin.settings.streakPauses.originManual')
    // A one-day period reads as a single day, detected by the server itself.
    expect(rows[1].text()).toContain('portal.admin.settings.streakPauses.single')
    expect(rows[1].text()).toContain('portal.admin.settings.streakPauses.originAuto')
  })

  it('says so when no day is paused', async () => {
    const wrapper = await loaded([])

    expect(wrapper.find('.set-pause-item').exists()).toBe(false)
    expect(wrapper.get('.set-pause-empty').exists()).toBe(true)
  })

  it('declares a period, then empties its two fields', async () => {
    const wrapper = await loaded([])
    await declare(wrapper, '2026-12-05', '2026-12-11')

    expect(addPause).toHaveBeenCalledWith('2026-12-05', '2026-12-11')
    expect(wrapper.findAll('.set-pause-item')).toHaveLength(1)
    expect(wrapper.findAll('input[type="date"]').map(i => i.element.value)).toEqual(['', ''])
    expect(showToast).toHaveBeenCalledWith('common.saved', TOAST_TYPE.OK)
  })

  it('words a refusal of the server and keeps the dates typed', async () => {
    const wrapper = await loaded([])
    vi.spyOn(console, 'error').mockImplementation(() => {})
    addPause.mockRejectedValueOnce(new Error('pause_too_long'))
    await declare(wrapper, '2020-01-01', '2026-12-11')

    expect(showToast).toHaveBeenCalledWith(`${ERROR_SCOPE}.pause_too_long`, TOAST_TYPE.ERR)
    expect(wrapper.findAll('input[type="date"]').map(i => i.element.value)).toEqual([
      '2020-01-01',
      '2026-12-11',
    ])
  })

  it('asks before a removal, then sends the day the period starts on', async () => {
    const wrapper = await loaded()
    await wrapper.get('.set-pause-del').trigger('click')
    await flushPromises()

    expect(confirm).toHaveBeenCalled()
    expect(removePause).toHaveBeenCalledWith(DECLARED.start)
    expect(wrapper.find('.set-pause-item').exists()).toBe(false)
  })

  it('removes nothing when the admin says no', async () => {
    confirm.mockResolvedValue(false)
    const wrapper = await loaded()
    await wrapper.get('.set-pause-del').trigger('click')
    await flushPromises()

    expect(removePause).not.toHaveBeenCalled()
    expect(wrapper.findAll('.set-pause-item')).toHaveLength(2)
  })
})
