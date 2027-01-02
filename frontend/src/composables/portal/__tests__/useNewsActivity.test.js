/**
 * What is sent of the news: shown once, opened at most once every ten seconds, and a smiley
 * the screen only shows once the server kept it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import i18n from '@/i18n'
import { useNewsActivity } from '@/composables/portal/useNewsActivity'
import { NEWS_OPENING_GAP_MS } from '@/constants/newsActivity'

const apiPost = vi.fn()
const apiPut = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiPost, apiPut }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

const sent = () => apiPost.mock.calls.map(([url]) => url)
const item = () => reactive({ id: 7, reactions: { counts: { like: 2 }, mine: null } })

describe('useNewsActivity', () => {
  beforeEach(() => {
    i18n.global.locale.value = 'fr'
    vi.useFakeTimers()
    apiPost.mockReset().mockResolvedValue({})
    apiPut.mockReset()
    showToast.mockReset()
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('says once that a news item was shown, and each real opening', () => {
    const { noteShown, noteOpened } = useNewsActivity()
    noteShown(1)
    noteShown(1)
    for (let click = 0; click < 5; click++) noteOpened(1)
    noteOpened(2)
    vi.advanceTimersByTime(NEWS_OPENING_GAP_MS)
    noteOpened(1)
    expect(sent()).toEqual([
      '/api/portal/news/1/seen',
      '/api/portal/news/1/opened',
      '/api/portal/news/2/opened',
      '/api/portal/news/1/opened',
    ])
  })

  it('keeps quiet when a count is lost', async () => {
    apiPost.mockRejectedValue(new Error('http_500'))
    const { noteShown, noteOpened } = useNewsActivity()
    noteShown(1)
    noteOpened(1)
    await vi.runAllTimersAsync()
    expect(showToast).not.toHaveBeenCalled()
  })

  it('shows a smiley once it is kept, and sends one at a time', async () => {
    let answer
    apiPut.mockImplementationOnce(() => new Promise(resolve => (answer = resolve)))
    const { react } = useNewsActivity()
    const news = item()

    const sending = react(news, 'love')
    await react(news, 'like')
    expect(news.reactions).toEqual({ counts: { like: 2 }, mine: null, busy: true })
    expect(apiPut).toHaveBeenCalledExactlyOnceWith('/api/portal/news/7/reaction', {
      reaction: 'love',
    })

    answer({ reactions: { counts: { like: 2, love: 1 }, mine: 'love' } })
    await sending
    expect(news.reactions).toEqual({ counts: { like: 2, love: 1 }, mine: 'love' })
  })

  it.each([
    [
      'http_500',
      "Votre réaction n'est pas partie. Réessayez.",
      { counts: { like: 2 }, mine: null, busy: false },
      undefined,
    ],
    [
      'not_found',
      "Cette actualité n'existe plus.",
      { counts: { like: 2 }, mine: null, busy: false },
      undefined,
    ],
    [
      'news_over',
      'Cette actualité est terminée : elle ne prend plus de réactions.',
      { counts: { like: 2 }, mine: null, busy: false },
      false,
    ],
    [
      'news_reactions_off',
      "Les réactions viennent d'être coupées sur cette actualité.",
      null,
      undefined,
    ],
  ])(
    'after %s, says so and shows what the next page would',
    async (code, words, reactions, live) => {
      apiPut.mockRejectedValue(new Error(code))
      const news = item()
      await useNewsActivity().react(news, 'love')
      expect(showToast).toHaveBeenCalledExactlyOnceWith(words, 'err')
      expect(news.reactions).toEqual(reactions)
      expect(news.live).toBe(live)
    },
  )

  it('asks nothing where the reactions are cut', async () => {
    await useNewsActivity().react({ id: 7, reactions: null }, 'love')
    expect(apiPut).not.toHaveBeenCalled()
  })
})
