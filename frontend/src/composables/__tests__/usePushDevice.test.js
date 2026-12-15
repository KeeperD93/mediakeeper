/**
 * Handing this browser's push box to the portal, taking it back, and the list.
 *
 * The module keeps its state at top level, so each test re-imports it fresh;
 * otherwise one test's "already registered" would leak into the next.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const apiGet = vi.fn()
const apiPost = vi.fn()
const apiDelete = vi.fn()

vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet, apiPost, apiDelete }),
}))

const KEY =
  'BKw0VvJ7VPC_0VrDhcGD3oGpj1w323Lfawax-WCtrC-iVbOveVX_GiGe4kG40aWonPWNQyPeBhVEBzBj0kCg5bw'
const BOX = {
  endpoint: 'https://push.example.net/push/abc',
  keys: { p256dh: 'device-public-key', auth: 'device-secret' },
}

function browser({ permission = 'granted', subscription = null } = {}) {
  const unsubscribe = vi.fn(async () => true)
  const made = {
    endpoint: BOX.endpoint,
    toJSON: () => BOX,
    unsubscribe,
  }
  const pushManager = {
    getSubscription: vi.fn(async () => subscription),
    subscribe: vi.fn(async () => made),
  }
  vi.stubGlobal('isSecureContext', true)
  vi.stubGlobal('Notification', {
    permission,
    requestPermission: vi.fn(async () => permission),
  })
  vi.stubGlobal('navigator', {
    serviceWorker: { ready: Promise.resolve({ pushManager }) },
  })
  return { pushManager, made, unsubscribe }
}

async function load() {
  vi.resetModules()
  const module = await import('@/composables/portal/usePushDevice')
  return module.usePushDevice()
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  apiGet.mockResolvedValue(null)
  apiPost.mockResolvedValue({ ok: true })
  apiDelete.mockResolvedValue({ ok: true })
})

describe('what the instance says of itself', () => {
  it('reads an instance that cannot send', async () => {
    browser()
    apiGet.mockResolvedValue({ key: KEY, ready: false })
    const push = await load()

    expect(await push.checkInstance()).toBe(false)
    expect(push.instanceReady.value).toBe(false)
    expect(apiGet).toHaveBeenCalledWith('/api/portal/push/key')
  })

  it('reads an instance that can', async () => {
    browser()
    apiGet.mockResolvedValue({ key: KEY, ready: true })
    const push = await load()

    expect(await push.checkInstance()).toBe(true)
    expect(push.instanceReady.value).toBe(true)
  })

  it('learns it from the key it asks for before subscribing', async () => {
    browser()
    apiGet.mockResolvedValue({ key: KEY, ready: false })
    const push = await load()

    await push.enable()

    // The box is still handed over: it will serve the day sending is back on.
    expect(push.instanceReady.value).toBe(false)
    expect(apiPost).toHaveBeenCalled()
  })
})

describe('turning notifications on for this device', () => {
  it('asks the browser, subscribes it, and hands the box over', async () => {
    const { pushManager } = browser()
    apiGet.mockResolvedValue({ key: KEY, ready: true })
    const push = await load()

    const done = await push.enable()

    expect(done).toBe(true)
    expect(push.registered.value).toBe(true)
    expect(pushManager.subscribe).toHaveBeenCalledWith({
      userVisibleOnly: true,
      applicationServerKey: expect.any(Uint8Array),
    })
    expect(apiPost).toHaveBeenCalledWith('/api/portal/push/subscribe', {
      endpoint: BOX.endpoint,
      p256dh: BOX.keys.p256dh,
      auth: BOX.keys.auth,
    })
  })

  it('turns the key into the 65 bytes the browser expects', async () => {
    const { pushManager } = browser()
    apiGet.mockResolvedValue({ key: KEY })
    const push = await load()

    await push.enable()

    const sent = pushManager.subscribe.mock.calls[0][0].applicationServerKey
    expect(sent).toBeInstanceOf(Uint8Array)
    expect(sent.length).toBe(65)
    expect(sent[0]).toBe(4)
  })

  it('hands nothing over when the person says no', async () => {
    const { pushManager } = browser({ permission: 'denied' })
    const push = await load()

    expect(await push.enable()).toBe(false)
    expect(push.registered.value).toBe(false)
    expect(pushManager.subscribe).not.toHaveBeenCalled()
    expect(apiPost).not.toHaveBeenCalled()
  })

  it('hands nothing over when the instance holds no key', async () => {
    const { pushManager } = browser()
    apiGet.mockResolvedValue({ key: '' })
    const push = await load()

    expect(await push.enable()).toBe(false)
    expect(pushManager.subscribe).not.toHaveBeenCalled()
  })

  it('reuses a subscription the browser already has', async () => {
    const existing = { endpoint: BOX.endpoint, toJSON: () => BOX, unsubscribe: vi.fn() }
    const { pushManager } = browser({ subscription: existing })
    apiGet.mockResolvedValue({ key: KEY })
    const push = await load()

    await push.enable()

    expect(pushManager.subscribe).not.toHaveBeenCalled()
    expect(apiPost).toHaveBeenCalledWith('/api/portal/push/subscribe', expect.any(Object))
  })
})

describe('turning them off for this device', () => {
  it('takes the box back on both sides', async () => {
    const existing = {
      endpoint: BOX.endpoint,
      toJSON: () => BOX,
      unsubscribe: vi.fn(async () => true),
    }
    browser({ subscription: existing })
    const push = await load()

    await push.disable()

    expect(apiPost).toHaveBeenCalledWith('/api/portal/push/unsubscribe', {
      endpoint: BOX.endpoint,
    })
    expect(existing.unsubscribe).toHaveBeenCalled()
    expect(push.registered.value).toBe(false)
  })

  it('still lets the browser go when the portal already forgot it', async () => {
    const existing = {
      endpoint: BOX.endpoint,
      toJSON: () => BOX,
      unsubscribe: vi.fn(async () => true),
    }
    browser({ subscription: existing })
    apiPost.mockRejectedValue(new Error('not_found'))
    const push = await load()

    await push.disable()

    expect(existing.unsubscribe).toHaveBeenCalled()
    expect(push.registered.value).toBe(false)
  })
})

describe('the device list', () => {
  it('reads the account devices', async () => {
    browser()
    apiGet.mockResolvedValue({ devices: [{ id: 1, label: 'Chrome · Windows' }] })
    const push = await load()

    await push.loadDevices()

    expect(apiGet).toHaveBeenCalledWith('/api/portal/push/devices')
    expect(push.devices.value).toHaveLength(1)
  })

  it('drops the forgotten one from the list without reloading', async () => {
    browser()
    apiGet.mockResolvedValue({ devices: [{ id: 1 }, { id: 2 }] })
    const push = await load()
    await push.loadDevices()

    await push.forget(1)

    expect(apiDelete).toHaveBeenCalledWith('/api/portal/push/devices/1')
    expect(push.devices.value.map(d => d.id)).toEqual([2])
  })

  it('asks for a test and answers what happened', async () => {
    browser()
    apiPost.mockResolvedValue({ reached: 2, gone: 0 })
    const push = await load()

    const answer = await push.sendTest()

    expect(apiPost).toHaveBeenCalledWith('/api/portal/push/test')
    expect(answer).toEqual({ reached: 2, gone: 0 })
  })
})

describe('what this browser already did', () => {
  it('knows it is registered when a subscription stands', async () => {
    browser({ subscription: { endpoint: BOX.endpoint } })
    const push = await load()

    expect(await push.refresh()).toBe(true)
    expect(push.registered.value).toBe(true)
  })

  it('knows it is not when none does', async () => {
    browser()
    const push = await load()

    expect(await push.refresh()).toBe(false)
  })

  it('says nothing is registered on a browser without a worker', async () => {
    vi.stubGlobal('navigator', {})
    const push = await load()

    expect(await push.refresh()).toBe(false)
  })
})
