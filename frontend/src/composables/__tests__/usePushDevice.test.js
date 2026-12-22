/** Handing this browser's push box to the portal, taking it back, and the list. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { BOX, api, box, browser, load, portal, resetBench } from './_pushDeviceBench'

vi.mock('@/composables/useApi', () => ({ useApi: () => api }))

const SUBSCRIBE = '/api/portal/push/subscribe'
const { apiDelete, apiFetch, apiGet, apiPost } = api

beforeEach(resetBench)

describe('what the instance says of itself', () => {
  it.each([true, false])('reads whether it can send: %s', async ready => {
    browser()
    portal({ ready })
    const push = await load()

    expect(await push.checkInstance()).toBe(ready)
    expect(push.instanceReady.value).toBe(ready)
    // Refused, it must not send the page to the sign-in.
    expect(apiFetch).toHaveBeenCalledWith('/api/portal/push/key', { redirectOn401: false })
  })

  it('learns it from the key it asks for before subscribing', async () => {
    browser()
    portal({ ready: false })
    const push = await load()

    await push.enable()

    // The box is still handed over: it will serve the day sending is back on.
    expect(push.instanceReady.value).toBe(false)
    expect(apiPost).toHaveBeenCalledWith(SUBSCRIBE, expect.any(Object))
  })
})

describe('turning notifications on for this device', () => {
  it('asks the browser, subscribes it, and hands the box over', async () => {
    const { pushManager } = browser()
    const push = await load()

    expect(await push.enable()).toBe(true)

    expect(push.registered.value).toBe(true)
    expect(pushManager.subscribe).toHaveBeenCalledWith({
      userVisibleOnly: true,
      applicationServerKey: expect.any(Uint8Array),
    })
    expect(apiPost).toHaveBeenCalledWith(SUBSCRIBE, {
      endpoint: BOX.endpoint,
      p256dh: BOX.keys.p256dh,
      auth: BOX.keys.auth,
    })
  })

  it('turns the key into the 65 bytes the browser expects', async () => {
    const { pushManager } = browser()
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
    portal({ key: '' })
    const push = await load()

    expect(await push.enable()).toBe(false)
    expect(pushManager.subscribe).not.toHaveBeenCalled()
  })

  it('answers no, rather than wait for ever, on a page served without a worker', async () => {
    browser({ worker: false })
    const push = await load()

    expect(await push.enable()).toBe(false)
    expect(push.busy.value).toBe(false)
  })

  it('reuses a subscription the browser already has', async () => {
    const { pushManager } = browser({ subscription: box() })
    const push = await load()

    await push.enable()

    expect(pushManager.subscribe).not.toHaveBeenCalled()
    expect(apiPost).toHaveBeenCalledWith(SUBSCRIBE, expect.any(Object))
  })
})

describe('turning them off for this device', () => {
  it.each([
    ['takes the box back on both sides', false],
    ['still lets the browser go when the portal already forgot it', true],
  ])('%s', async (_label, forgotten) => {
    const subscription = box()
    browser({ subscription })
    if (forgotten) apiPost.mockRejectedValue(new Error('not_found'))
    const push = await load()

    await push.disable()

    expect(apiPost).toHaveBeenCalledWith('/api/portal/push/unsubscribe', {
      endpoint: BOX.endpoint,
    })
    expect(subscription.unsubscribe).toHaveBeenCalled()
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

describe('whose notifications this browser gets', () => {
  it.each([
    ['this account, when the portal holds its box for it', true],
    ['somebody else, or nobody any more, when it does not', false],
  ])('%s', async (_label, held) => {
    browser({ subscription: box() })
    portal({ held })
    const push = await load()

    expect(await push.refresh()).toBe(held)
    expect(push.registered.value).toBe(held)
    expect(apiPost).toHaveBeenCalledWith('/api/portal/push/held', { endpoint: BOX.endpoint })
  })

  it.each([
    ['has no box', {}],
    ['runs no worker', { worker: false }],
  ])('nobody, without asking, when it %s', async (_label, options) => {
    browser(options)
    const push = await load()

    expect(await push.refresh()).toBe(false)
    expect(apiPost).not.toHaveBeenCalled()
  })

  it('nobody on a browser without workers at all', async () => {
    vi.stubGlobal('navigator', {})
    const push = await load()

    expect(await push.refresh()).toBe(false)
  })
})
