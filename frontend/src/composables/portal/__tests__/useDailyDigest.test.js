/**
 * useDailyDigest: the view the account keeps survives two quick switches, a news item
 * is marked read once, the new Portal version is marked opened once, and the polls are
 * handed over.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'

import { aPoll } from '@/__tests__/pollFixtures'
import { useDailyDigest } from '@/composables/portal/useDailyDigest'
import { usePolls } from '@/composables/portal/usePolls'

const apiGet = vi.fn()
const apiPost = vi.fn()
const apiPut = vi.fn()
const showToast = vi.fn()

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost, apiPut }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

const news = (id, isNew) => ({ id, title: `Test news ${id}`, content: 'Hello.', is_new: isNew })

async function setup(digest = { news: [news(1, true), news(2, false)] }) {
  let api
  mount(
    defineComponent({
      setup() {
        api = useDailyDigest()
        return () => h('div')
      },
    }),
  )
  apiGet.mockResolvedValue({ dismissed: false, compact: false, digest })
  await api.load()
  return api
}

describe('useDailyDigest', () => {
  beforeEach(() => {
    apiGet.mockReset()
    apiPost.mockReset().mockResolvedValue({})
    apiPut.mockReset()
    showToast.mockReset()
  })

  it('keeps the last view chosen when an earlier save fails after it', async () => {
    const api = await setup()
    let failFirst
    apiPut
      .mockImplementationOnce(() => new Promise((_, reject) => (failFirst = reject)))
      .mockResolvedValueOnce({ compact: false })

    const first = api.setCompact(true)
    await api.setCompact(false)
    failFirst(new Error('http_500'))
    await first

    expect(api.compact.value).toBe(false)
    expect(showToast).not.toHaveBeenCalled()
  })

  it('hands over the polls it came with, those of the last reading alone', async () => {
    const { polls } = usePolls()
    await setup({ news: [], polls: [aPoll({ id: 7 }), aPoll({ id: 8 })] })
    expect(polls.value.map(poll => poll.id)).toEqual([7, 8])
    await setup(null)
    expect(polls.value).toEqual([])
  })

  it('keeps a view switched while the digest was still loading', async () => {
    const api = await setup()
    let answer
    apiGet.mockImplementationOnce(() => new Promise(resolve => (answer = resolve)))
    apiPut.mockResolvedValue({ compact: true })

    const loading = api.load({ force: true })
    await api.setCompact(true)
    answer({ dismissed: false, compact: false, digest: { news: [] } })
    await loading

    expect(api.compact.value).toBe(true)
  })

  it.each([
    ['answers first', ['kept', 'fresh']],
    ['answers last', ['fresh', 'kept']],
  ])('shows the digest asked last, when the one before it %s', async (_, order) => {
    const api = await setup(null)
    const answers = {}
    for (const name of ['kept', 'fresh']) {
      apiGet.mockImplementationOnce(() => new Promise(resolve => (answers[name] = resolve)))
    }
    const readings = { kept: api.load(), fresh: api.load({ force: true }) }
    for (const name of order) {
      answers[name]({ dismissed: false, compact: false, digest: { news: [], name } })
      await readings[name]
      // Until it came, the window waits: it never shows one, then the other.
      expect(api.loading.value).toBe(name === 'kept' && order[0] === 'kept')
    }
    expect(api.digest.value.name).toBe('fresh')
    expect(await readings.kept).toBe(false)
  })

  it('takes the view the account keeps when nothing was switched meanwhile', async () => {
    const api = await setup()
    apiGet.mockResolvedValueOnce({ dismissed: false, compact: true, digest: { news: [] } })

    await api.load({ force: true })

    expect(api.compact.value).toBe(true)
  })

  it('marks a news item read once, dismissed, and only a new one, and notes each opening', async () => {
    const api = await setup()

    api.readNews(1)
    api.readNews(1)
    api.readNews(2)

    expect(apiPost.mock.calls.map(([url]) => url)).toEqual([
      '/api/portal/news/1/opened',
      '/api/portal/news/read/1?dismissed=true',
      '/api/portal/news/2/opened',
    ])
    expect(api.digest.value.news[0].is_new).toBe(false)
  })

  it('marks the new version opened once, and never one already opened', async () => {
    const api = await setup({ news: [], release: { version: '1.2.3', is_new: true } })

    api.openRelease()
    api.openRelease()

    expect(apiPost.mock.calls).toEqual([['/api/portal/changelog/seen', { version: '1.2.3' }]])
    expect(api.digest.value.release.is_new).toBe(false)
  })

  it('asks nothing when the digest has no version', async () => {
    const api = await setup({ news: [], release: null })

    api.openRelease()

    expect(apiPost).not.toHaveBeenCalled()
  })

  it('reads on close the new items shown whole, then closes for the day', async () => {
    const api = await setup()

    api.noteNewsSeen(1)
    api.noteNewsSeen(2)
    await api.dismiss()

    expect(apiPost.mock.calls.map(([url]) => url)).toEqual([
      '/api/portal/news/read/1?dismissed=true',
      '/api/portal/daily-digest/dismiss',
    ])
  })

  it.each([
    ['1.2.3', { version: '1.2.3', is_new: true }],
    [null, null],
  ])('says on close which version it showed: %s', async (release, shown) => {
    const api = await setup({ news: [], release: shown })

    await api.dismiss()

    expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/daily-digest/dismiss', { release })
  })
})
