import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ref } from 'vue'
import { useBackendHealth } from '@/composables/useBackendHealth'

function makeRouter({ name = 'home' } = {}) {
  return {
    currentRoute: ref({ name }),
    push: vi.fn().mockResolvedValue(undefined),
  }
}

function jsonResponse(body) {
  return { ok: true, json: () => Promise.resolve(body) }
}

function makeDeps(overrides = {}) {
  const router = overrides.router ?? makeRouter()
  return {
    fetchApiResponse: overrides.fetchApiResponse ?? vi.fn(),
    router,
    reload: overrides.reload ?? vi.fn(),
    setInterval: overrides.setInterval ?? vi.fn(() => 1),
    clearInterval: overrides.clearInterval ?? vi.fn(),
  }
}

describe('useBackendHealth', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    sessionStorage.clear()
  })

  it('initial state: not down, no boot id stored', () => {
    const deps = makeDeps()
    const h = useBackendHealth(deps)
    expect(h.backendDown.value).toBe(false)
  })

  it('skips polling on /login route', async () => {
    const router = makeRouter({ name: 'login' })
    const fetchApiResponse = vi.fn()
    const deps = makeDeps({ router, fetchApiResponse })
    const h = useBackendHealth(deps)
    await h.tick()
    expect(fetchApiResponse).not.toHaveBeenCalled()
    expect(h.backendDown.value).toBe(false)
  })

  it('flips backendDown=true after 3 consecutive failures', async () => {
    const fetchApiResponse = vi.fn().mockResolvedValue({ ok: false })
    const deps = makeDeps({ fetchApiResponse })
    const h = useBackendHealth(deps)

    await h.tick()
    expect(h.backendDown.value).toBe(false)
    await h.tick()
    expect(h.backendDown.value).toBe(false)
    await h.tick()
    expect(h.backendDown.value).toBe(true)
  })

  it('treats network exceptions as failures', async () => {
    const fetchApiResponse = vi.fn().mockRejectedValue(new Error('offline'))
    const deps = makeDeps({ fetchApiResponse })
    const h = useBackendHealth(deps)

    await h.tick()
    await h.tick()
    await h.tick()
    expect(h.backendDown.value).toBe(true)
  })

  it('reloads the page on reconnect when boot_id is unchanged', async () => {
    const fetchApiResponse = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ status: 'ok', boot_id: 'AAA' })) // first ok → store
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce(jsonResponse({ status: 'ok', boot_id: 'AAA' })) // reconnect

    const reload = vi.fn()
    const deps = makeDeps({ fetchApiResponse, reload })
    const h = useBackendHealth(deps)

    await h.tick() // first success — known boot
    await h.tick()
    await h.tick()
    await h.tick()
    expect(h.backendDown.value).toBe(true)
    await h.tick() // reconnect, same boot
    expect(reload).toHaveBeenCalledTimes(1)
    expect(h.backendDown.value).toBe(false)
  })

  it.each([
    ['noticed while it was down', 3],
    ['too quick to be noticed', 0],
  ])('loads the new version in place when boot_id changes: a restart %s', async (_, failures) => {
    const fetchApiResponse = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ status: 'ok', boot_id: 'AAA' }))
    for (let i = 0; i < failures; i++) fetchApiResponse.mockResolvedValueOnce({ ok: false })
    fetchApiResponse.mockResolvedValue(jsonResponse({ status: 'ok', boot_id: 'BBB' }))
    const deps = makeDeps({ fetchApiResponse })
    const h = useBackendHealth(deps)

    for (let i = 0; i <= failures; i++) await h.tick()
    expect(h.backendDown.value).toBe(failures > 0)
    await h.tick()

    expect(deps.reload).toHaveBeenCalledTimes(1)
    expect(h.backendDown.value).toBe(false)
    // Nobody is signed out of a session the restart left alone.
    expect(deps.router.push).not.toHaveBeenCalled()
    expect(fetchApiResponse.mock.calls.every(([url]) => url === '/api/health')).toBe(true)
    expect(sessionStorage).toHaveLength(0)

    // Should the page go on, it asks for one reload, not one every five seconds.
    await h.tick()
    expect(deps.reload).toHaveBeenCalledTimes(1)
  })

  it('falls back to reload when the response carries no boot_id (legacy backend)', async () => {
    const fetchApiResponse = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ status: 'ok' })) // no boot_id
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce(jsonResponse({ status: 'ok' })) // still no boot_id

    const reload = vi.fn()
    const deps = makeDeps({ fetchApiResponse, reload })
    const h = useBackendHealth(deps)

    await h.tick()
    await h.tick()
    await h.tick()
    await h.tick()
    expect(h.backendDown.value).toBe(true)
    await h.tick()
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('memorises boot_id arriving on the recovery tick when no prior value was known', async () => {
    const fetchApiResponse = vi
      .fn()
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce(jsonResponse({ status: 'ok', boot_id: 'FIRST' }))

    const reload = vi.fn()
    const deps = makeDeps({ fetchApiResponse, reload })
    const h = useBackendHealth(deps)

    await h.tick()
    await h.tick()
    await h.tick()
    expect(h.backendDown.value).toBe(true)
    await h.tick()
    expect(reload).toHaveBeenCalledTimes(1)
    expect(h.backendDown.value).toBe(false)
  })

  it('start/stop control the polling timer', () => {
    const setIntervalFn = vi.fn(() => 42)
    const clearIntervalFn = vi.fn()
    const deps = makeDeps({ setInterval: setIntervalFn, clearInterval: clearIntervalFn })
    const h = useBackendHealth(deps)

    h.start()
    expect(setIntervalFn).toHaveBeenCalledTimes(1)
    h.start()
    expect(setIntervalFn).toHaveBeenCalledTimes(1)
    h.stop()
    expect(clearIntervalFn).toHaveBeenCalledWith(42)
  })
})
