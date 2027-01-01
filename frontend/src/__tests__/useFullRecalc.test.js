/**
 * Following a full recalculation: how far it is, asked again and again while it runs; what the last
 * simulation found, read once it is there; what is refused, or whose answer is lost on the way.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent } from 'vue'
import { mount } from '@vue/test-utils'

const api = {
  getFullRecalc: vi.fn(),
  getFullRecalcReadiness: vi.fn(),
  getFullRecalcSimulation: vi.fn(),
  simulateFullRecalc: vi.fn(),
  applyFullRecalc: vi.fn(),
  undoFullRecalc: vi.fn(),
}
vi.mock('@/composables/portal/usePortalAdminDebug', () => ({ usePortalAdminDebug: () => api }))

import { useFullRecalc } from '@/composables/portal/useFullRecalc'
import { RECALC_FOLLOW_MS, RECALC_LOOK_AGAIN_MS } from '@/constants/fullRecalc'

const FIRST = '2026-03-10T12:00:00+00:00'
const SECOND = '2026-03-10T13:00:00+00:00'
const status = (job = null, more = {}) => ({
  awaited_since: null,
  undoable: null,
  has_simulation: false,
  job,
  ...more,
})
const job = (work, state, more = {}) => ({ work, state, as_of: FIRST, error: null, ...more })
const found = (asOf = FIRST) => ({ as_of: asOf, plan: 'plan', rows: [] })
const simulated = (asOf = FIRST) =>
  status(job('simulate', 'done', { as_of: asOf }), { has_simulation: true })

const onChanged = vi.fn()
let wrapper
async function followed(first = status()) {
  api.getFullRecalc.mockResolvedValue(first)
  let recalc
  wrapper = mount(
    defineComponent({
      setup: () => {
        recalc = useFullRecalc(onChanged)
        return () => null
      },
    }),
  )
  await vi.advanceTimersByTimeAsync(0)
  return recalc
}

describe('useFullRecalc', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.resetAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.getFullRecalcReadiness.mockResolvedValue({ zone_chosen: true })
    api.getFullRecalcSimulation.mockResolvedValue(found())
  })
  afterEach(() => {
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('asks often while something runs, seldom otherwise, and no more once the page is left', async () => {
    const recalc = await followed(status(job('simulate', 'running')))
    expect(recalc.isRunning.value).toBe(true)
    expect(api.getFullRecalcReadiness).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(3 * RECALC_FOLLOW_MS)
    expect(api.getFullRecalc).toHaveBeenCalledTimes(4)

    api.getFullRecalc.mockResolvedValue(status())
    await vi.advanceTimersByTimeAsync(RECALC_FOLLOW_MS)
    expect(recalc.readiness.value).toEqual({ zone_chosen: true })
    await vi.advanceTimersByTimeAsync(RECALC_LOOK_AGAIN_MS - 1)
    expect(api.getFullRecalc).toHaveBeenCalledTimes(5)
    await vi.advanceTimersByTimeAsync(1)
    expect(api.getFullRecalc).toHaveBeenCalledTimes(6)

    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(2 * RECALC_LOOK_AGAIN_MS)
    expect(api.getFullRecalc).toHaveBeenCalledTimes(6)
  })

  it('reads a simulation once, and the next one over it, without what was kept of the first', async () => {
    const recalc = await followed(simulated())
    expect(recalc.simulation.value).toEqual(found())
    recalc.keep(1, 'test_trophy', true)
    await vi.advanceTimersByTimeAsync(RECALC_LOOK_AGAIN_MS)
    expect(api.getFullRecalcSimulation).toHaveBeenCalledTimes(1)
    expect(recalc.isKept(1, 'test_trophy')).toBe(true)

    // Launched from another tab.
    api.getFullRecalc.mockResolvedValue(simulated(SECOND))
    api.getFullRecalcSimulation.mockResolvedValue(found(SECOND))
    await vi.advanceTimersByTimeAsync(RECALC_LOOK_AGAIN_MS)
    expect(recalc.simulation.value).toEqual(found(SECOND))
    expect(recalc.kept.value.size).toBe(0)
  })

  it('keeps the simulation that a refused application leaves', async () => {
    const recalc = await followed(
      status(job('apply', 'failed', { error: 'plan_changed' }), { has_simulation: true }),
    )
    expect(recalc.simulation.value).toEqual(found())
  })

  it('applies the moment and the plan it showed, with what is kept, then tells the page', async () => {
    const recalc = await followed(simulated())
    recalc.keep(1, 'test_trophy', true)
    recalc.keep(2, 'test_trophy', true)
    recalc.keep(2, 'test_trophy', false)
    api.applyFullRecalc.mockResolvedValue(status(job('apply', 'running'), { has_simulation: true }))
    await recalc.apply()
    expect(api.applyFullRecalc).toHaveBeenCalledWith(FIRST, 'plan', [
      { user_id: 1, achievement_id: 'test_trophy' },
    ])
    expect(onChanged).not.toHaveBeenCalled()

    api.getFullRecalc.mockResolvedValue(status(job('apply', 'done')))
    await vi.advanceTimersByTimeAsync(RECALC_FOLLOW_MS)
    expect(onChanged).toHaveBeenCalledTimes(1)
    expect(recalc.simulation.value).toBeNull()
    expect(recalc.kept.value.size).toBe(0)
  })

  it('tells the page nothing of a simulation: nobody moved', async () => {
    const recalc = await followed()
    api.simulateFullRecalc.mockResolvedValue(status(job('simulate', 'running')))
    await recalc.simulate()
    api.getFullRecalc.mockResolvedValue(simulated())
    await vi.advanceTimersByTimeAsync(RECALC_FOLLOW_MS)
    expect(recalc.simulation.value).toEqual(found())
    expect(onChanged).not.toHaveBeenCalled()
  })

  it('undoes the one it shows', async () => {
    const recalc = await followed(status(null, { undoable: { as_of: SECOND, until: SECOND } }))
    api.undoFullRecalc.mockResolvedValue(status(job('undo', 'running')))
    await recalc.undo()
    expect(api.undoFullRecalc).toHaveBeenCalledWith(SECOND)
  })

  it('does not hear an answer older than what was just begun', async () => {
    const recalc = await followed()
    let answerLate
    api.getFullRecalc.mockReturnValue(new Promise(resolve => (answerLate = resolve)))
    await vi.advanceTimersByTimeAsync(RECALC_LOOK_AGAIN_MS)
    api.simulateFullRecalc.mockResolvedValue(status(job('simulate', 'running')))
    await recalc.simulate()
    answerLate(status())
    await vi.advanceTimersByTimeAsync(0)
    expect(recalc.isRunning.value).toBe(true)
  })

  it('says why nothing began, and what runs instead', async () => {
    const recalc = await followed()
    api.simulateFullRecalc.mockRejectedValue(new Error('already_running'))
    api.getFullRecalc.mockResolvedValue(status(job('apply', 'running')))
    await recalc.simulate()
    expect(recalc.refusal.value).toBe('already_running')
    expect(recalc.isRunning.value).toBe(true)
    expect(recalc.isAsking.value).toBe(false)
  })

  it('takes a lost answer for no refusal when the server says that it began', async () => {
    const recalc = await followed(simulated())
    api.applyFullRecalc.mockRejectedValue(new TypeError('Failed to fetch'))
    api.getFullRecalc.mockResolvedValue(status(job('apply', 'running')))
    await recalc.apply()
    expect(recalc.refusal.value).toBe('')

    api.getFullRecalc.mockResolvedValue(simulated())
    await vi.advanceTimersByTimeAsync(RECALC_FOLLOW_MS)
    await recalc.apply()
    expect(recalc.refusal.value).toBe('Failed to fetch')
  })

  it('goes on asking a server that does not answer, and hides nothing it knew', async () => {
    const recalc = await followed(status(job('apply', 'running')))
    api.getFullRecalc.mockRejectedValue(new TypeError('Failed to fetch'))
    await vi.advanceTimersByTimeAsync(RECALC_FOLLOW_MS)
    expect(recalc.isLost.value).toBe(true)
    expect(recalc.isRunning.value).toBe(true)
    api.getFullRecalc.mockResolvedValue(status(job('apply', 'interrupted')))
    await vi.advanceTimersByTimeAsync(RECALC_FOLLOW_MS)
    expect(recalc.isLost.value).toBe(false)
    expect(recalc.isRunning.value).toBe(false)
  })

  it('works without the list of what is ready: the server refuses by itself', async () => {
    api.getFullRecalcReadiness.mockRejectedValue(new Error('http_500'))
    const recalc = await followed(simulated())
    expect(recalc.readiness.value).toBeNull()
    expect(recalc.isLost.value).toBe(false)
    expect(recalc.simulation.value).toEqual(found())
  })
})
