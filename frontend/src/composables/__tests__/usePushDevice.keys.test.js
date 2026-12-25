/**
 * A push service refuses every message signed with another key than the one the browser
 * subscribed with. The portal may have changed keys since: a database put back from elsewhere.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { BOX, KEY, api, box, browser, load, portal, resetBench } from './_pushDeviceBench'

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
    await push.enable()

    expect(subscription.unsubscribe).not.toHaveBeenCalled()
    expect(pushManager.subscribe).not.toHaveBeenCalled()
  })
})
