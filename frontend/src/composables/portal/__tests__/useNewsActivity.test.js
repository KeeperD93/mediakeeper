/**
 * What is sent of the news: shown once, opened at most once every ten seconds, and a smiley
 * the screen only shows once the server kept it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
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

const ALICE = 42
const sent = () => apiPost.mock.calls.map(([url]) => url)
const reactionsSent = () => apiPut.mock.calls.map(([, { reaction }]) => reaction)
const item = () => reactive({ id: 7, reactions: { counts: { like: 2 }, mine: null } })
/** A server that answers when told to, with the smiley it then keeps. */
function slowly() {
  let answer
  apiPut.mockImplementation(() => new Promise(resolve => (answer = resolve)))
  return mine => answer({ reactions: { counts: {}, mine } })
}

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

  it('says together and once which titles were shown, and each real opening', () => {
    const { noteShown, noteOpened } = useNewsActivity()
    noteShown(ALICE, [1, 2])
    noteShown(ALICE, [1, 2])
    noteShown(ALICE, [])
    noteShown(ALICE, [2, 3])
    expect(apiPost.mock.calls).toEqual([
      ['/api/portal/news/seen', { member: ALICE, news: [1, 2] }],
      ['/api/portal/news/seen', { member: ALICE, news: [3] }],
    ])
    apiPost.mockClear()
    for (let click = 0; click < 5; click++) noteOpened(ALICE, 1)
    noteOpened(ALICE, 2)
    vi.advanceTimersByTime(NEWS_OPENING_GAP_MS)
    noteOpened(ALICE, 1)
    expect(apiPost.mock.calls[0][1]).toEqual({ member: ALICE })
    expect(sent()).toEqual([
      '/api/portal/news/1/opened',
      '/api/portal/news/2/opened',
      '/api/portal/news/1/opened',
    ])
  })

  it('says them again for another member, on the page that stayed open', () => {
    const { noteShown } = useNewsActivity()
    noteShown(ALICE, [1, 2])
    noteShown(ALICE + 1, [1, 2])
    expect(apiPost.mock.calls.map(([, body]) => body)).toEqual([
      { member: ALICE, news: [1, 2] },
      { member: ALICE + 1, news: [1, 2] },
    ])
  })

  it('keeps quiet when a count is lost', async () => {
    apiPost.mockRejectedValue(new Error('http_500'))
    const { noteShown, noteOpened } = useNewsActivity()
    noteShown(ALICE, [1])
    noteOpened(ALICE, 1)
    await vi.runAllTimersAsync()
    expect(showToast).not.toHaveBeenCalled()
  })

  it('shows a smiley once it is kept', async () => {
    const answer = slowly()
    const news = item()

    const sending = useNewsActivity().react(ALICE, news, 'love')
    expect(news.reactions).toEqual({ counts: { like: 2 }, mine: null })
    expect(apiPut).toHaveBeenCalledExactlyOnceWith('/api/portal/news/7/reaction', {
      member: ALICE,
      reaction: 'love',
    })

    answer('love')
    await sending
    expect(news.reactions).toEqual({ counts: {}, mine: 'love' })
  })

  // What the member presses while the first one is on its way, as the smileys send it: null for
  // the one still shown as theirs.
  it.each([
    ['another one', null, ['like', 'love'], ['like', 'love']],
    ['several', null, ['like', 'love', 'sad', 'wow'], ['like', 'wow']],
    ['the same, out of patience', null, ['like', 'like'], ['like']],
    ['another one, then the first again', null, ['like', 'love', 'like'], ['like']],
    ['back to the one they had', 'party', ['like', null], ['like', 'party']],
    ['take it back, twice', 'party', [null, null], [null]],
    ['take it back, then another one', 'party', [null, 'love'], [null, 'love']],
  ])('keeps the last choice, one sent at a time: %s', async (_what, mine, pressed, sentInTurn) => {
    const answer = slowly()
    const { react } = useNewsActivity()
    const news = reactive({ id: 7, reactions: { counts: {}, mine } })

    const [sending] = pressed.map(one => react(ALICE, news, one))
    for (const [index, one] of sentInTurn.entries()) {
      expect(reactionsSent()).toEqual(sentInTurn.slice(0, index + 1))
      answer(one)
      await flushPromises()
    }
    await sending
    expect(reactionsSent()).toEqual(sentInTurn)
    expect(news.reactions.mine).toBe(sentInTurn.at(-1))
  })

  it('says that the next one did not leave, and shows the one that did', async () => {
    const answer = slowly()
    const { react } = useNewsActivity()
    const news = item()
    const sending = react(ALICE, news, 'like')
    react(ALICE, news, 'love')
    apiPut.mockRejectedValue(new Error('http_500'))
    answer('like')
    await sending
    expect(news.reactions.mine).toBe('like')
    expect(showToast).toHaveBeenCalledOnce()

    // Nothing is left waiting: the next press is a new one.
    apiPut.mockReset().mockResolvedValue({ reactions: { counts: {}, mine: null } })
    await react(ALICE, news, null)
    expect(reactionsSent()).toEqual([null])
  })

  it.each([
    [
      'http_500',
      "Votre réaction n'est pas partie. Réessayez.",
      { counts: { like: 2 }, mine: null },
      undefined,
    ],
    ['not_found', "Cette actualité n'existe plus.", { counts: { like: 2 }, mine: null }, undefined],
    [
      'news_another_account',
      "Un autre compte s'est connecté dans ce navigateur : rien n'a été envoyé.",
      { counts: { like: 2 }, mine: null },
      undefined,
    ],
    [
      'news_over',
      'Cette actualité est terminée : elle ne prend plus de réactions.',
      { counts: { like: 2 }, mine: null },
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
      await useNewsActivity().react(ALICE, news, 'love')
      expect(showToast).toHaveBeenCalledExactlyOnceWith(words, 'err')
      expect(news.reactions).toEqual(reactions)
      expect(news.live).toBe(live)
    },
  )

  it('asks nothing where the reactions are cut', async () => {
    await useNewsActivity().react(ALICE, { id: 7, reactions: null }, 'love')
    expect(apiPut).not.toHaveBeenCalled()
  })
})
