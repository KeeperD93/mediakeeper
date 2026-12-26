/** What this browser remembers of an account is shown to nobody else who signs in here. */
import { beforeEach, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import { aPoll } from '@/__tests__/pollFixtures'

const apiGet = vi.fn()
const apiPost = vi.fn()
const profile = ref(null)
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost }) }))
vi.mock('@/composables/portal/useNotifications', () => ({
  useNotifications: () => ({ forgetPoll: vi.fn() }),
}))
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => ({ profile }) }))

import { usePolls } from '../usePolls'

const { polls, adopt, refresh, ownAnswer, choiceOf, edit, send } = usePolls()
let member = 0
const signIn = () => {
  profile.value = { user_id: ++member }
  localStorage.setItem(`mk_poll_key_${member}`, String(member).padStart(32, '0'))
}

beforeEach(() => {
  apiGet.mockReset()
  apiPost.mockReset()
  signIn()
})

it('forgets the anonymous answers of an account once another one signs in', async () => {
  const poll = aPoll({ anonymous: true, shows_names: false, answered: true, answer: null })
  apiPost.mockResolvedValue({ here: true, answer: { picks: [1] } })
  await adopt([poll])
  expect(ownAnswer(poll).answer).toEqual({ picks: [1] })

  signIn()
  let answer
  apiPost.mockReturnValue(new Promise(resolve => (answer = resolve)))
  const reading = adopt([poll])
  // Before the server said anything of the second account.
  expect(ownAnswer(poll)).toBeUndefined()
  answer({ here: true, answer: { picks: [0] } })
  await reading
  expect(ownAnswer(poll).answer).toEqual({ picks: [0] })
})

it('drops what an account was writing when another one signed in from another tab', async () => {
  const poll = aPoll({ options: [], free_text: true, votes: [0], answered: false, answer: null })
  await adopt([poll])
  edit(poll, { picks: [0], text: 'A secret' })
  // The window stayed open, and the page still shows the first account.
  apiGet.mockResolvedValue({ items: [poll], member: member + 1 })
  await refresh()
  await flushPromises()
  expect(choiceOf(polls.value[0])).toEqual({ picks: [], text: '' })
})

it('opens again for the account the server answered, before the page knows it', async () => {
  const poll = aPoll({ answered: false, answer: null })
  await adopt([poll])
  edit(poll, { picks: [1] })
  await adopt([poll], member + 1)
  expect(choiceOf(polls.value[0])).toEqual({ picks: [], text: '' })

  apiPost.mockResolvedValue({ ok: true, xp: 0 })
  apiGet.mockResolvedValue({ items: [poll], member: member + 1 })
  edit(poll, { picks: [0] })
  await send(poll)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(expect.stringMatching(/answer$/), {
    member: member + 1,
    picks: [0],
    revision: poll.revision,
  })
})
