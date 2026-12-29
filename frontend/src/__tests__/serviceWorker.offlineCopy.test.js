/**
 * The installed app's service worker: the page it keeps for offline use is the last one
 * the server gave, never an error, another file or an address it was sent on to.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { cwd } from 'node:process'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const source = readFileSync(resolve(cwd(), 'public/sw.js'), 'utf-8')
const ORIGIN = 'https://mk.test'
const page = version => reply(version, { type: 'text/html; charset=utf-8' })

function reply(body, { type, ok = true, redirected = false }) {
  const response = { body, ok, redirected, headers: new Headers({ 'content-type': type }) }
  return { ...response, clone: () => response }
}

let listeners
let kept
let fetchMock

beforeEach(() => {
  listeners = {}
  kept = new Map([['/portal', { body: 'version 1' }]])
  fetchMock = vi.fn()
  const caches = {
    open: async () => ({ put: async (key, response) => kept.set(key, response) }),
    match: async key => kept.get(key),
  }
  const self = {
    location: { origin: ORIGIN },
    skipWaiting: () => {},
    addEventListener: (type, listener) => {
      listeners[type] = listener
    },
  }
  new Function('self', 'caches', 'fetch', source)(self, caches, fetchMock)
})

async function install() {
  let installed
  listeners.install({ waitUntil: work => (installed = work) })
  await installed
}

async function open(path) {
  let answered
  const pending = []
  listeners.fetch({
    request: { url: `${ORIGIN}${path}`, mode: 'navigate' },
    respondWith: answer => {
      answered = answer
    },
    waitUntil: work => pending.push(work),
  })
  const response = await answered
  await Promise.all(pending)
  return response.body
}

describe('service worker — the page it opens', () => {
  it('is asked of the server, never taken from the copy the browser kept', async () => {
    fetchMock.mockResolvedValue(page('version 2'))
    await open('/portal/tickets')
    await install()

    const asked = fetchMock.mock.calls.map(([request, how]) => [request.url ?? request, how?.cache])
    expect(asked).toEqual([
      [`${ORIGIN}/portal/tickets`, 'no-cache'],
      ['/portal', 'no-cache'],
      ['/manifest.json', 'no-cache'],
    ])
    expect(kept.get('/portal').body).toBe('version 2')
  })
})

describe('service worker — the page kept for offline use', () => {
  it('follows the version last opened, whatever the address', async () => {
    fetchMock.mockResolvedValueOnce(page('version 2'))
    expect(await open('/login?logged_out=1')).toBe('version 2')

    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    expect(await open('/portal/lists')).toBe('version 2')
  })

  it.each([
    ['an error page', () => reply('502', { type: 'text/html', ok: false })],
    ['another file', () => reply('{}', { type: 'application/json' })],
    ['a page it was sent on to', () => reply('x', { type: 'text/html', redirected: true })],
  ])('is not replaced by %s', async (_, answer) => {
    fetchMock.mockResolvedValueOnce(answer())
    await open('/portal')

    expect(kept.get('/portal').body).toBe('version 1')
  })
})
