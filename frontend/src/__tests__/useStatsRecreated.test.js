/**
 * Relinking recreated titles: checking never writes, relinking asks first, and
 * every outcome says what happened in the admin's own words.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { TOAST_TYPE } from '@/constants/toast'

const m = vi.hoisted(() => ({
  apiPost: vi.fn(),
  confirm: vi.fn(),
}))
const MESSAGES = vi.hoisted(() => ({
  'stats.recreated.found': '{n} to relink',
  'stats.recreated.none': 'nothing to relink',
  'stats.recreated.done': '{rows} rows updated',
  'stats.repair.errNoSource': 'no media source',
  'stats.recreated.errLookup': 'server did not answer',
  'common.apiError.recalculation_running': 'a recalculation is running',
}))
const render = (key, named = {}) =>
  (MESSAGES[key] ?? key).replace(/\{(\w+)\}/g, (_, name) => named[name])

vi.mock('@/i18n', () => ({ default: { global: { t: (key, named) => render(key, named) } } }))
vi.mock('vue-i18n', () => ({
  // t(key), t(key, named) or t(key, named, count) — the plural form this uses.
  useI18n: () => ({ t: (key, a) => render(key, typeof a === 'number' ? { n: a } : a) }),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiPost: m.apiPost }),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => m.confirm }))

import { useStatsRecreated } from '@/composables/useStatsRecreated'

const ENDPOINT = '/api/stats/migrate/recreated-items'

describe('useStatsRecreated', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    m.confirm.mockResolvedValue(true)
  })

  it('checks without writing and says how many titles would move', async () => {
    m.apiPost.mockResolvedValueOnce({
      candidates: 3,
      paired: 2,
      skipped: 1,
      applied: false,
      details: [{ title: 'Test Series', to: 'Test-Series', kind: 'episode', count: 2 }],
      skipped_titles: [{ title: 'Other', reason: 'episode_not_found', kind: 'episode', count: 1 }],
    })
    const tool = useStatsRecreated()

    await tool.look()

    expect(m.apiPost).toHaveBeenCalledWith(ENDPOINT, { apply: false })
    expect(tool.paired.value).toBe(2)
    expect(tool.skipped.value).toHaveLength(1)
    expect(tool.status.value).toEqual({ type: TOAST_TYPE.INFO, text: '2 to relink' })
  })

  it('says so when there is nothing to relink', async () => {
    m.apiPost.mockResolvedValueOnce({ candidates: 0, paired: 0, skipped: 0, applied: false })
    const tool = useStatsRecreated()

    await tool.look()

    expect(tool.status.value).toEqual({ type: TOAST_TYPE.OK, text: 'nothing to relink' })
  })

  it('does not call the history up to date while titles are left aside', async () => {
    m.apiPost.mockResolvedValueOnce({
      candidates: 4,
      paired: 0,
      applied: false,
      skipped_titles: [{ title: 'Other', reason: 'episode_not_found', kind: 'episode', count: 4 }],
    })
    const tool = useStatsRecreated()

    await tool.look()

    expect(tool.status.value).toBeNull()
    expect(tool.skipped.value).toHaveLength(1)
  })

  it('asks before relinking and does nothing when the answer is no', async () => {
    m.confirm.mockResolvedValueOnce(false)
    const tool = useStatsRecreated()

    await tool.relink()

    expect(m.confirm).toHaveBeenCalledOnce()
    expect(m.apiPost).not.toHaveBeenCalled()
  })

  it('relinks once confirmed and counts the rows that moved', async () => {
    m.apiPost.mockResolvedValueOnce({
      candidates: 1,
      paired: 1,
      skipped: 0,
      applied: true,
      rewritten: { playback_sessions: 72, playback_completions: 56, series_name: 128 },
    })
    const tool = useStatsRecreated()

    await tool.relink()

    expect(m.apiPost).toHaveBeenCalledWith(ENDPOINT, { apply: true })
    expect(tool.status.value).toEqual({ type: TOAST_TYPE.OK, text: '256 rows updated' })
  })

  it("gives the server's own reason when the repair cannot start", async () => {
    m.apiPost.mockResolvedValueOnce({ error: 'no_active_media_source' })
    const tool = useStatsRecreated()

    await tool.look()

    expect(tool.status.value).toEqual({ type: TOAST_TYPE.ERR, text: 'no media source' })
    expect(tool.report.value).toBeNull()
  })

  it('reports a lookup the server could not run', async () => {
    m.apiPost.mockResolvedValueOnce({ error: 'lookup_failed' })
    const tool = useStatsRecreated()

    await tool.look()

    expect(tool.status.value).toEqual({ type: TOAST_TYPE.ERR, text: 'server did not answer' })
  })

  it('tells to wait while everything is recalculated', async () => {
    m.apiPost.mockResolvedValueOnce({
      candidates: 2,
      paired: 2,
      applied: false,
      error: 'recalculation_running',
    })
    const tool = useStatsRecreated()

    await tool.relink()

    expect(tool.status.value).toEqual({ type: TOAST_TYPE.ERR, text: 'a recalculation is running' })
  })

  it('stays quiet when the session ended mid-call', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    m.apiPost.mockRejectedValueOnce(new Error('session_ended'))
    const tool = useStatsRecreated()

    await tool.look()

    expect(tool.status.value).toBeNull()
    expect(tool.running.value).toBe(false)
  })

  it('names the failed action when the call throws', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    m.apiPost.mockRejectedValueOnce(new Error('http_500'))
    const tool = useStatsRecreated()

    await tool.look()

    expect(tool.status.value.type).toBe(TOAST_TYPE.ERR)
    expect(tool.running.value).toBe(false)
  })
})

describe('useStatsRecreated, more titles than the server names', () => {
  it('counts the episodes and films of them all, on both sides', async () => {
    const lines = Array.from({ length: 50 }, (_, n) => ({ title: `Test ${n}`, count: 2 }))
    m.apiPost.mockResolvedValueOnce({
      candidates: 330,
      paired: 109,
      details: lines,
      skipped: 221,
      skipped_titles: lines,
      applied: false,
    })
    const tool = useStatsRecreated()
    expect([tool.skippedCount.value, tool.skippedUnnamed.value]).toEqual([0, 0])
    await tool.look()
    expect([tool.skippedCount.value, tool.skippedUnnamed.value]).toEqual([221, 121])
    expect([tool.paired.value, tool.unnamed.value]).toEqual([109, 9])
  })
})
