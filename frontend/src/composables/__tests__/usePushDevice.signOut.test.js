/**
 * Signing out stops the notifications of this browser, whoever they were for; they start
 * again by themselves when that same account signs back in here, and for nobody else.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { STORAGE_KEYS } from '@/constants/storage'
import { BOX, MARK, api, box, browser, load, portal, resetBench } from './_pushDeviceBench'

vi.mock('@/composables/useApi', () => ({ useApi: () => api }))

const { apiFetch, apiPost } = api
const stored = () => JSON.parse(localStorage.getItem(STORAGE_KEYS.PUSH_PAUSED))
const paused = (...marks) => localStorage.setItem(STORAGE_KEYS.PUSH_PAUSED, JSON.stringify(marks))
const subscribed = () => apiPost.mock.calls.some(([url]) => url.endsWith('/subscribe'))

beforeEach(resetBench)

describe('signing out', () => {
  it('gives the portal the address to stop at, and leaves it as it is until then', async () => {
    const subscription = box()
    browser({ subscription })
    const push = await load()

    await expect(push.address()).resolves.toBe(BOX.endpoint)

    // The session stands if the sign-out fails, and its notifications with it.
    expect(subscription.unsubscribe).not.toHaveBeenCalled()
    expect(stored()).toBeNull()
  })

  it('lets go once it is over, and keeps nothing but the mark the portal answered', async () => {
    const subscription = box()
    browser({ subscription })
    portal({ held: true })
    const push = await load()
    await push.refresh()

    await push.letGo(MARK)

    expect(subscription.unsubscribe).toHaveBeenCalledTimes(1)
    expect(push.registered.value).toBe(false)
    expect(stored()).toEqual([MARK])
    expect(localStorage).toHaveLength(1)
  })

  it('remembers each account that did, once', async () => {
    browser({ subscription: box() })
    paused('mark-of-bob', MARK)

    await (await load()).letGo(MARK)

    expect(stored()).toEqual(['mark-of-bob', MARK])
  })

  it('remembers nobody when the box was held for nobody', async () => {
    browser({ subscription: box() })

    await (await load()).letGo(null)

    expect(stored()).toBeNull()
  })

  it('has no address where notifications were never turned on', async () => {
    browser()
    const push = await load()

    await expect(push.address()).resolves.toBeNull()
    await expect(push.letGo(null)).resolves.toBeUndefined()
  })
})

describe('signing in', () => {
  it('starts again for the account that signed out here, then forgets its mark', async () => {
    const { pushManager } = browser()
    paused('mark-of-bob', MARK)
    const push = await load()

    await push.resume()

    expect(pushManager.subscribe).toHaveBeenCalledTimes(1)
    expect(subscribed()).toBe(true)
    expect(push.registered.value).toBe(true)
    expect(stored()).toEqual(['mark-of-bob'])
  })

  it('stops those of the account before, and keeps its mark for its return', async () => {
    const subscription = box()
    const { pushManager } = browser({ subscription })
    portal({ released: 'mark-of-bob' })
    const push = await load()

    await push.resume()

    expect(apiFetch).toHaveBeenCalledWith('/api/portal/push/release', {
      method: 'POST',
      body: JSON.stringify({ endpoint: BOX.endpoint }),
      redirectOn401: false,
    })
    // What a push service still holds for them must not ring either.
    expect(subscription.unsubscribe).toHaveBeenCalledTimes(1)
    expect(stored()).toEqual(['mark-of-bob'])
    expect(pushManager.subscribe).not.toHaveBeenCalled()
  })

  it.each([
    ['settled', { ok: true }],
    ['given up', new Error('http_502')],
  ])('is under way until this browser is %s', async (_label, answer) => {
    browser({ subscription: box() })
    const push = await load()
    expect(push.resumeUnderWay()).toBeNull()
    if (answer instanceof Error) apiFetch.mockRejectedValue(answer)

    const run = push.resume()

    expect(push.resumeUnderWay()).toBe(run)
    await run.catch(() => {})
    expect(push.resumeUnderWay()).toBeNull()
  })

  it('touches nothing when the box is their own', async () => {
    const subscription = box()
    browser({ subscription })
    const push = await load()

    await push.resume()

    expect(subscription.unsubscribe).not.toHaveBeenCalled()
    expect(stored()).toBeNull()
  })

  it('leaves another account to turn them on itself', async () => {
    const { pushManager } = browser()
    paused('mark-of-bob')
    const push = await load()

    await push.resume()

    // A mark is asked for without making a pair.
    expect(apiFetch.mock.calls.map(([url]) => url)).toEqual(['/api/portal/push/key?make=false'])
    expect(pushManager.subscribe).not.toHaveBeenCalled()
    expect(subscribed()).toBe(false)
    expect(stored()).toEqual(['mark-of-bob'])
  })

  it.each([
    ['nobody signed out here', 'granted', null],
    ['the browser no longer allows them', 'denied', [MARK]],
    ['what the browser kept is not a list', 'granted', { mark: MARK }],
  ])('asks nothing when %s', async (_label, permission, kept) => {
    browser({ permission })
    localStorage.setItem(STORAGE_KEYS.PUSH_PAUSED, JSON.stringify(kept))
    const push = await load()

    await push.resume()

    expect(apiFetch).not.toHaveBeenCalled()
  })

  it('follows a permission given since from another part of the page', async () => {
    browser({ permission: 'default' })
    paused(MARK)
    const push = await load()
    globalThis.Notification.permission = 'granted'
    const { usePushDevice } = await import('@/composables/portal/usePushDevice')
    usePushDevice()

    await push.resume()

    expect(subscribed()).toBe(true)
  })

  it('tries again next time when the portal could not take the box', async () => {
    browser()
    paused(MARK)
    apiPost.mockRejectedValue(new Error('http_502'))
    const push = await load()

    await expect(push.resume()).rejects.toThrow('http_502')

    expect(push.registered.value).toBe(false)
    expect(stored()).toEqual([MARK])
  })
})
