/**
 * A push service refuses every message signed with another key than the one the browser
 * subscribed with. The portal may have changed keys since: a database put back from elsewhere.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { pausedMarks } from '@/utils/portal/pausedPush'
import { BOX, KEY, MARK, api, box, browser, load, portal, resetBench } from './_pushDeviceBench'

vi.mock('@/composables/useApi', () => ({ useApi: () => api }))

const bytesOf = key =>
  Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), one => one.charCodeAt(0)).buffer
const OTHER_KEY = KEY.replace('BKw0', 'BKw1')
const openedWith = key => ({ ...box(), options: { applicationServerKey: key && bytesOf(key) } })
const told = () => api.apiPost.mock.calls.map(([url, body]) => [url.split('/').at(-1), body])

beforeEach(resetBench)

describe('a browser subscribed with a key the portal no longer has', () => {
  it('subscribes again when notifications are turned on', async () => {
    const subscription = openedWith(OTHER_KEY)
    const { pushManager } = browser({ subscription })

    await (await load()).enable()

    expect(subscription.unsubscribe).toHaveBeenCalledTimes(1)
    const [[{ applicationServerKey }]] = pushManager.subscribe.mock.calls
    expect(applicationServerKey.buffer).toEqual(bytesOf(KEY))
    // The portal forgets the box nobody can write to, then holds the new one.
    expect(told()).toEqual([
      ['unsubscribe', { endpoint: BOX.endpoint }],
      ['subscribe', expect.objectContaining({ endpoint: BOX.endpoint })],
    ])
  })

  it('does so by itself the next time the portal opens', async () => {
    const subscription = openedWith(OTHER_KEY)
    const { pushManager } = browser({ subscription })
    portal({ held: true })
    const push = await load()

    await push.resume()

    expect(subscription.unsubscribe).toHaveBeenCalledTimes(1)
    expect(pushManager.subscribe).toHaveBeenCalledTimes(1)
    expect(push.registered.value).toBe(true)
  })

  it('is taken up again at the next opening when it was cut short', async () => {
    const { pushManager, made } = browser({ subscription: openedWith(OTHER_KEY) })
    pushManager.subscribe.mockRejectedValueOnce(new Error('push service error'))
    portal({ held: true })
    const push = await load()

    await expect(push.resume()).rejects.toThrow('push service error')
    expect(push.registered.value).toBe(false)
    expect(pausedMarks()).toEqual([MARK])

    // The portal forgot the box, and the browser let go of it.
    portal({ held: false })
    pushManager.getSubscription.mockResolvedValue(null)
    await push.resume()

    expect(told().at(-1)).toEqual(['subscribe', expect.objectContaining(made.toJSON().keys)])
    expect(push.registered.value).toBe(true)
    expect(pausedMarks()).toEqual([])
  })

  it('is not said to be on by an answer that came too late', async () => {
    const { pushManager } = browser({ subscription: openedWith(OTHER_KEY) })
    pushManager.subscribe.mockRejectedValue(new Error('push service error'))
    const push = await load()
    api.apiPost.mockImplementation(async url => {
      // The settings asked whose box it is just before the portal was told to forget it.
      if (url.endsWith('/unsubscribe')) push.registered.value = true
      return { held: true }
    })

    await expect(push.resume()).rejects.toThrow('push service error')

    expect(push.registered.value).toBe(false)
  })

  it('shows the box it has now in a list already on screen', async () => {
    browser({ subscription: openedWith(OTHER_KEY) })
    portal({ held: true })
    api.apiGet.mockResolvedValue({ devices: [{ id: 2 }] })
    const push = await load()

    await push.resume()

    expect(api.apiGet).toHaveBeenCalledWith('/api/portal/push/devices')
    expect(push.devices.value).toEqual([{ id: 2 }])
  })

  it('does it in one tab when several open together', async () => {
    const { pushManager } = browser({ subscription: openedWith(OTHER_KEY) })
    let isHeld = false
    navigator.locks = {
      request: async (_name, { ifAvailable }, work) => {
        expect(ifAvailable).toBe(true)
        if (isHeld) return work(null)
        isHeld = true
        try {
          return await work({})
        } finally {
          isHeld = false
        }
      },
    }
    portal({ held: true })
    const push = await load()

    await Promise.all([push.resume(), push.resume()])

    expect(pushManager.subscribe).toHaveBeenCalledTimes(1)
    // The next opening finds the lock given back.
    await push.resume()
    expect(pushManager.subscribe).toHaveBeenCalledTimes(2)
  })

  it('subscribes again when the portal has no key at all any more', async () => {
    const { pushManager } = browser({ subscription: openedWith(OTHER_KEY) })
    portal({ held: true, known: null })
    const push = await load()

    await push.resume()

    expect(pushManager.subscribe).toHaveBeenCalledTimes(1)
    expect(push.registered.value).toBe(true)
  })

  it('stays off when somebody took it off their list', async () => {
    const { pushManager } = browser({ subscription: openedWith(OTHER_KEY) })
    portal({ held: false })

    await (await load()).resume()

    expect(pushManager.subscribe).not.toHaveBeenCalled()
  })
})

describe('a browser that has nothing to change', () => {
  it.each([
    ['the key is the one of the portal', KEY],
    ['the browser does not say which key it used', null],
  ])('keeps its box when %s', async (_label, key) => {
    const subscription = openedWith(key)
    const { pushManager } = browser({ subscription })
    portal({ held: true })
    const push = await load()

    await push.resume()
    // An ordinary opening asks for nothing more than whose box it is.
    expect(api.apiFetch.mock.calls.map(([url]) => url)).toEqual(['/api/portal/push/release'])
    expect(told()).toEqual([])
    await push.enable()

    expect(subscription.unsubscribe).not.toHaveBeenCalled()
    expect(pushManager.subscribe).not.toHaveBeenCalled()
  })
})
