/**
 * Answering: what is sent, what is kept when it fails, and what the member is told when
 * nobody knows whether it went through.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import { aPoll } from '@/__tests__/pollFixtures'

const apiGet = vi.fn()
const apiPost = vi.fn()
const forgetPoll = vi.fn()
const showToast = vi.fn()
const profile = ref({ user_id: 1 })
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/portal/useNotifications', () => ({
  useNotifications: () => ({ forgetPoll }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => ({ profile }) }))

import { usePolls } from '../usePolls'

const open = changes => aPoll({ answered: false, answer: null, reward: null, ...changes })
const anonymous = changes =>
  open({ anonymous: true, names_visible: false, shows_names: false, ...changes })
const { polls, pointed, pointAt, adopt, refresh, ownAnswer, choiceOf, edit, send } = usePolls()
/** What the server says of the polls from now on. */
const nowSays = list => apiGet.mockResolvedValue({ items: list, member })
const posted = path =>
  apiPost.mock.calls.filter(([url]) => url.endsWith(path)).map(([, body]) => body)

let member = 0
beforeEach(async () => {
  vi.resetAllMocks()
  localStorage.clear()
  profile.value = { user_id: ++member } // nothing left of the test before
  await adopt([])
})

describe('an answer that goes through', () => {
  it('sends what is picked in order, then reads the polls again and nothing else', async () => {
    const poll = open({ multiple: true, revision: 3 })
    await adopt([poll])
    edit(poll, { picks: [1, 0] })
    apiPost.mockResolvedValue({ ok: true, xp: 100 })
    nowSays([open({ answered: true, answer: { picks: [0, 1] }, revision: 3 })])

    expect(await send(poll)).toEqual({ outcome: 'saved', xp: 100 })
    expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/polls/7/answer', {
      member,
      revision: 3,
      picks: [0, 1],
    })
    expect(apiGet).toHaveBeenCalledExactlyOnceWith('/api/portal/polls')
    expect(ownAnswer(polls.value[0])).toEqual({ here: true, answer: { picks: [0, 1] } })
    expect(forgetPoll).toHaveBeenCalledExactlyOnceWith(7)
  })

  it('shows it even when the polls cannot be read again', async () => {
    const poll = open()
    await adopt([poll])
    edit(poll, { picks: [1] })
    apiPost.mockResolvedValue({ ok: true, xp: 0 })
    apiGet.mockRejectedValue(new Error('http_502'))
    await send(poll)
    expect(polls.value[0]).toMatchObject({ answered: true, answer: { picks: [1] } })
  })

  it('sends a text only when its place is picked', async () => {
    const poll = open({ free_text: true })
    await adopt([poll])
    apiPost.mockResolvedValue({ ok: true, xp: 0 })
    nowSays([poll])
    edit(poll, { picks: [2], text: '  A western  ' })
    await send(poll)
    edit(poll, { picks: [0], text: 'A western' })
    await send(poll)
    expect(posted('/answer')).toEqual([
      { member, revision: 1, picks: [2], text: 'A western' },
      { member, revision: 1, picks: [0] },
    ])
  })
})

describe('an anonymous answer', () => {
  it('comes with the key of this browser, kept before it leaves', async () => {
    const poll = anonymous()
    await adopt([poll])
    edit(poll, { picks: [0] })
    let keptThen
    apiPost.mockImplementation(async url => {
      if (url.endsWith('/mine')) return { here: true, answer: { picks: [0] } }
      keptThen = localStorage.getItem(`mk_poll_key_${member}`)
      return { ok: true, xp: 0 }
    })
    nowSays([anonymous({ answered: true })])
    await send(poll)
    const [{ key }] = posted('/answer')
    expect(key).toMatch(/^[0-9a-f]{32}$/)
    expect(keptThen).toBe(key)
    // The list cannot say what it was: this browser remembers.
    expect(ownAnswer(polls.value[0])).toEqual({ here: true, answer: { picks: [0] } })
  })

  it('is asked back with that key, and never without one', async () => {
    await adopt([anonymous({ answered: true })])
    expect(apiPost).not.toHaveBeenCalled()
    expect(ownAnswer(polls.value[0])).toEqual({ here: false, answer: null })

    const key = 'a'.repeat(32)
    localStorage.setItem(`mk_poll_key_${member}`, key)
    apiPost.mockResolvedValue({ here: true, answer: { picks: [1] } })
    await adopt([anonymous({ answered: true })])
    expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/polls/7/mine', { key })
    expect(choiceOf(polls.value[0]).picks).toEqual([1])
  })

  const reads = () => posted('/mine').length
  const key = 'a'.repeat(32)

  it('is asked back at each reading: another tab may change it, an administrator take it out', async () => {
    localStorage.setItem(`mk_poll_key_${member}`, key)
    apiPost.mockResolvedValueOnce({ here: true, answer: { picks: [0] } })
    await adopt([anonymous({ answered: true })])
    nowSays([anonymous({ answered: true })])
    for (const answer of [{ picks: [1] }, null]) {
      apiPost.mockResolvedValueOnce({ here: true, answer })
      await refresh()
      await flushPromises()
      expect(ownAnswer(polls.value[0])).toEqual({ here: true, answer })
    }
    expect(reads()).toBe(3)
  })

  it('is saved without waiting for that reading, which an older one never overrules', async () => {
    localStorage.setItem(`mk_poll_key_${member}`, key)
    const poll = anonymous()
    await adopt([poll])
    const late = []
    apiPost.mockImplementation(async url =>
      url.endsWith('/mine') ? new Promise(resolve => late.push(resolve)) : { ok: true, xp: 0 },
    )
    nowSays([anonymous({ answered: true })])
    edit(poll, { picks: [0] })
    expect((await send(poll)).outcome).toBe('saved')
    edit(polls.value[0], { picks: [1] })
    await send(polls.value[0])

    late[1]({ here: true, answer: { picks: [1] } })
    await flushPromises()
    late[0]({ here: true, answer: { picks: [0] } })
    await flushPromises()
    expect(ownAnswer(polls.value[0]).answer).toEqual({ picks: [1] })
  })

  it('refused as given elsewhere, cannot be changed from here any more', async () => {
    const poll = anonymous()
    await adopt([poll])
    edit(poll, { picks: [0] })
    apiPost.mockRejectedValue(new Error('poll_answered_elsewhere'))
    nowSays([anonymous({ answered: true })])
    expect(await send(poll)).toEqual({ outcome: 'refused', code: 'poll_answered_elsewhere' })
    expect(ownAnswer(polls.value[0]).here).toBe(false)
  })
})

describe('an answer that does not go through', () => {
  const picked = async poll => {
    await adopt([poll])
    edit(poll, { picks: [1] })
  }

  it('keeps what was picked, and says that it did not leave', async () => {
    const poll = open()
    await picked(poll)
    apiPost.mockRejectedValue(new Error('http_502'))
    nowSays([open()])
    expect(await send(poll)).toEqual({ outcome: 'failed', code: 'http_502' })
    expect(choiceOf(polls.value[0]).picks).toEqual([1])
    expect(forgetPoll).not.toHaveBeenCalled()
  })

  it('is found to be in when only the reply was lost', async () => {
    const poll = open()
    await picked(poll)
    apiPost.mockRejectedValue(new Error('Failed to fetch'))
    nowSays([open({ answered: true, answer: { picks: [1] } })])
    expect(await send(poll)).toEqual({ outcome: 'saved', xp: 0 })
    expect(forgetPoll).toHaveBeenCalledOnce()
  })

  it('is found to be in the same way when it is anonymous', async () => {
    const poll = anonymous()
    await picked(poll)
    apiPost.mockImplementation(async url => {
      if (!url.endsWith('/mine')) throw new Error('Failed to fetch')
      await flushPromises() // a slow one is waited for
      return { here: true, answer: { picks: [1] } }
    })
    nowSays([anonymous({ answered: true })])
    expect((await send(poll)).outcome).toBe('saved')
  })

  it('is found to be in when the server tidied the text', async () => {
    const written = { options: [], free_text: true, votes: [1], leading: [] }
    for (const former of [null, { picks: [0], text: 'A drama' }]) {
      const poll = open({ ...written, answered: !!former, answer: former })
      await adopt([poll])
      edit(poll, { picks: [0], text: 'A <b>western</b>' })
      apiPost.mockRejectedValue(new Error('Failed to fetch'))
      const kept = { picks: [0], text: 'A western' }
      nowSays([open({ ...written, answered: true, answer: kept })])
      expect((await send(poll)).outcome).toBe('saved')
      expect(ownAnswer(polls.value[0]).answer).toEqual(kept)
    }
  })

  it('is not taken for one that came from another tab, nor for one nobody had read', async () => {
    const poll = open()
    await picked(poll)
    apiPost.mockRejectedValue(new Error('Failed to fetch'))
    nowSays([open({ answered: true, answer: { picks: [0] } })])
    expect((await send(poll)).outcome).toBe('failed')

    const written = anonymous({ options: [], free_text: true, votes: [1], answered: true })
    localStorage.setItem(`mk_poll_key_${member}`, 'a'.repeat(32))
    await adopt([written]) // what was answered could not be read
    edit(written, { picks: [0], text: 'A western' })
    apiPost.mockImplementation(async url => {
      if (url.endsWith('/mine')) return { here: true, answer: { picks: [0], text: 'A drama' } }
      throw new Error('Failed to fetch')
    })
    nowSays([written])
    expect((await send(written)).outcome).toBe('failed')
  })

  it('is not taken for the change that was asked when the former answer is still there', async () => {
    const poll = open({ answered: true, answer: { picks: [0] } })
    await picked(poll)
    apiPost.mockRejectedValue(new Error('Failed to fetch'))
    nowSays([poll])
    expect((await send(poll)).outcome).toBe('failed')
  })

  it('says that nobody knows when nothing answers at all', async () => {
    const poll = open()
    await picked(poll)
    apiPost.mockRejectedValue(new Error('Failed to fetch'))
    apiGet.mockRejectedValue(new Error('Failed to fetch'))
    expect(await send(poll)).toEqual({ outcome: 'unknown' })
    expect(choiceOf(poll).picks).toEqual([1])
  })
})

describe('what was not sent yet', () => {
  it('outlives a reading, and the window', async () => {
    const poll = open({ free_text: true })
    await adopt([poll])
    edit(poll, { picks: [2], text: 'A western' })
    nowSays([open({ free_text: true, voters: 9 })])
    await refresh()
    expect(choiceOf(polls.value[0])).toMatchObject({ picks: [2], text: 'A western' })
    await adopt([open({ free_text: true })])
    expect(choiceOf(polls.value[0]).text).toBe('A western')
  })

  it.each([
    ['one of the answers', { free_text: true }, [0], {}, []],
    ['several of them', { free_text: true, multiple: true }, [0, 2], {}, []],
    ['« Other », further down', { free_text: true }, [2], { options: ['A', 'B', 'C'] }, [3]],
    ['« Other », taken out', { free_text: true }, [2], { free_text: false }, []],
    ['what is written', { options: [], free_text: true }, [0], { question: 'Which one?' }, [0]],
  ])('once the poll is corrected, keeps the text: %s', async (_what, asked, picks, now, left) => {
    const poll = open(asked)
    await adopt([poll])
    edit(poll, { picks, text: 'A western' })
    nowSays([open({ ...asked, ...now, revision: 2 })])
    await refresh()
    expect(choiceOf(polls.value[0])).toMatchObject({ picks: left, text: 'A western' })
  })

  it('is not shown to the next account that signs in here', async () => {
    const poll = open({ free_text: true })
    await adopt([poll])
    edit(poll, { picks: [2], text: 'A secret' })
    profile.value = { user_id: ++member }
    await adopt([poll])
    expect(choiceOf(poll)).toEqual({ picks: [], text: '' })
  })
})

describe('a notification about a poll that shows no more', () => {
  const GONE = [
    expect.stringMatching(/^(Ce sondage n'est plus affiché|This poll is no longer shown)\.$/),
    'warn',
  ]

  it('says so once, whether the window opens or was open already', async () => {
    pointAt('9')
    await adopt([open()])
    expect(showToast).toHaveBeenCalledExactlyOnceWith(...GONE)
    await adopt([open()])
    expect(showToast).toHaveBeenCalledOnce()

    pointAt('9')
    nowSays([])
    await refresh()
    expect(showToast).toHaveBeenCalledTimes(2)
    expect(showToast).toHaveBeenLastCalledWith(...GONE)
  })

  it('says nothing of one that is there, nor while nothing could be read', async () => {
    await adopt([open()])
    pointAt('9')
    apiGet.mockRejectedValue(new Error('http_502'))
    await refresh()
    pointAt('7')
    await adopt([open()])
    expect(showToast).not.toHaveBeenCalled()
    expect(pointed.value).toBe(7) // for its card to take
    pointAt(null)
  })
})

it('keeps the latest reading when an older one comes back after it', async () => {
  await adopt([open()])
  let late
  apiGet.mockReturnValueOnce(new Promise(resolve => (late = resolve)))
  const slow = refresh()
  nowSays([open({ voters: 9 })])
  await refresh()
  late({ items: [open({ voters: 4 })], member })
  await slow
  expect(polls.value[0].voters).toBe(9)
})
