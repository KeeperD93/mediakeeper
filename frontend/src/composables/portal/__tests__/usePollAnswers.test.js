/** The names under an answer, a page at a time: what failed is what is asked for again. */
import { beforeEach, expect, it, vi } from 'vitest'

const apiGet = vi.fn()
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))

import { usePollAnswers } from '../usePollAnswers'

const everybody = Array.from({ length: 25 }, (_, n) => ({ name: `Member ${n}` }))
const pages = () =>
  apiGet.mock.calls.map(([url]) => new URL(url, 'http://test').searchParams.get('page'))
let answering

beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  answering = true
  apiGet.mockReset().mockImplementation(async url => {
    if (!answering) throw new Error('http_502')
    const page = Number(new URL(url, 'http://test').searchParams.get('page'))
    return { total: everybody.length, items: everybody.slice((page - 1) * 20, page * 20) }
  })
})

it('reads the list again when the votes moved and that failed, not the page after it', async () => {
  const { items, failed, load, refresh, retry } = usePollAnswers(7, 0)
  await load()
  answering = false
  await refresh()
  expect(failed.value).toBe(true)
  expect(items.value).toHaveLength(20)

  answering = true
  await retry()
  expect(failed.value).toBe(false)
  expect(pages()).toEqual(['1', '1', '1'])
  expect(items.value).toHaveLength(20)
})

it('reads the next page again when that one failed', async () => {
  const { items, hasMore, load, loadMore, retry } = usePollAnswers(7, 0)
  await load()
  answering = false
  await loadMore()
  answering = true
  await retry()
  expect(pages()).toEqual(['1', '2', '2'])
  expect(items.value).toEqual(everybody)
  expect(hasMore.value).toBe(false)
})
