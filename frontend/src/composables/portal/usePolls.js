import { reactive, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { useNotifications } from '@/composables/portal/useNotifications'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useToast } from '@/composables/useToast'
import { POLL_OUTCOME, POLL_REFUSAL } from '@/constants/polls'
import { TOAST_TYPE } from '@/constants/toast'
import i18n from '@/i18n'
import { ensurePollKey, pollKey } from '@/utils/portal/pollKey'
import { placeToWrite } from '@/utils/portal/polls'

const POLLS_URL = '/api/portal/polls'
const REFUSALS = Object.values(POLL_REFUSAL)
const ELSEWHERE = Object.freeze({ here: false, answer: null })

// Shared by both views of the window, and kept once it closes.
const polls = ref([])
/** What was picked or written and not sent yet, by poll. */
const drafts = reactive({})
/** What this browser answered to the anonymous polls: the list cannot say it. */
const ownAnswers = reactive({})
/** The poll a notification is about: its card takes the focus as it shows. */
const pointed = ref(null)
let account = null
let latest = 0

const inOrder = picks => [...picks].sort((a, b) => a - b)
const words = text => (text ?? '').trim().replace(/\s+/g, ' ')

/** Whether two answers say the same: the server tidies the spaces of a text. */
export const sameAnswer = (one, other) =>
  inOrder(one?.picks ?? []).join() === inOrder(other?.picks ?? []).join() &&
  words(one?.text) === words(other?.text)

/**
 * The polls of the member: those the daily digest brought, read again on their own.
 *
 * After an answer, nothing else is asked for: with the numbers on show as they move, any
 * other call would leave its hour in a log, next to the one who just answered.
 */
export function usePolls() {
  const { apiGet, apiPost } = useApi()
  const { profile } = usePortalAuth()
  const { forgetPoll } = useNotifications()
  const { showToast } = useToast()

  /**
   * The answer of the member: `here` tells whether it can be changed from this browser,
   * `answer` is empty once an administrator took it out. Null before they answer, and
   * undefined while nobody knows.
   */
  function ownAnswer(poll) {
    if (!poll.answered) return null
    return poll.anonymous ? ownAnswers[poll.id] : { here: true, answer: poll.answer }
  }

  /** What the form shows: what was picked and not sent yet, else the answer in place. */
  const choiceOf = poll => drafts[poll.id] ?? { picks: [], text: '', ...ownAnswer(poll)?.answer }

  function edit(poll, changes) {
    drafts[poll.id] = { ...choiceOf(poll), ...changes, revision: poll.revision }
  }

  async function readOwn(poll) {
    const key = pollKey(account)
    if (!key) {
      ownAnswers[poll.id] = ELSEWHERE
      return
    }
    try {
      ownAnswers[poll.id] = await apiPost(`${POLLS_URL}/${poll.id}/mine`, { key })
    } catch {
      /* unknown until the next reading */
    }
  }

  async function take(list, isUnread) {
    for (const poll of list) {
      const draft = drafts[poll.id]
      // Its answers were corrected: the places picked no longer mean the same.
      if (draft && draft.revision !== poll.revision) edit(poll, { picks: [] })
    }
    polls.value = list
    // Deleted, or its result shown long enough: the window opens on the others.
    if (pointed.value && !list.some(poll => poll.id === pointed.value)) {
      pointed.value = null
      showToast(i18n.global.t('portal.polls.gone'), TOAST_TYPE.WARN)
    }
    await Promise.all(
      list
        .filter(poll => poll.open && poll.anonymous && poll.answered && isUnread(poll))
        .map(readOwn),
    )
  }

  /** The polls the digest came with. What another account left here is not theirs to see. */
  function adopt(list) {
    latest++
    const reader = profile.value?.user_id ?? null
    if (reader !== account) {
      for (const kept of [drafts, ownAnswers]) for (const id of Object.keys(kept)) delete kept[id]
      account = reader
    }
    return take(list, () => true)
  }

  /** Read again. What is on screen stays when the server does not answer. */
  async function refresh() {
    const request = ++latest
    try {
      const { items } = await apiGet(POLLS_URL)
      if (request === latest) await take(items, poll => !ownAnswers[poll.id])
      return true
    } catch {
      return false
    }
  }

  function noteSent(poll, answer) {
    delete drafts[poll.id]
    if (poll.anonymous) ownAnswers[poll.id] = { here: true, answer }
    const shown = polls.value.find(item => item.id === poll.id)
    if (shown) Object.assign(shown, { answered: true, answer: poll.anonymous ? null : answer })
    forgetPoll(poll.id)
  }

  /** Whether an answer nobody confirmed is in, now that the polls were read again. */
  async function isIn(poll, answer) {
    const now = polls.value.find(item => item.id === poll.id)
    if (!now?.answered) return false
    if (now.anonymous) await readOwn(now)
    return sameAnswer(ownAnswer(now)?.answer, answer)
  }

  /** Send what is picked. Returns how it went (`POLL_OUTCOME`), with the XP it paid or what refused it. */
  async function send(poll) {
    const { picks, text } = choiceOf(poll)
    const answer = { picks: inOrder(picks) }
    if (picks.includes(placeToWrite(poll))) answer.text = text.trim()
    const body = { ...answer, revision: poll.revision }
    if (poll.anonymous) body.key = ensurePollKey(account)
    try {
      const { xp } = await apiPost(`${POLLS_URL}/${poll.id}/answer`, body)
      noteSent(poll, answer)
      await refresh()
      return { outcome: POLL_OUTCOME.SAVED, xp }
    } catch (err) {
      const code = err.message
      if (code === POLL_REFUSAL.ANSWERED_ELSEWHERE) ownAnswers[poll.id] = ELSEWHERE
      const isRead = await refresh()
      if (REFUSALS.includes(code)) return { outcome: POLL_OUTCOME.REFUSED, code }
      if (!isRead) return { outcome: POLL_OUTCOME.UNKNOWN }
      if (!(await isIn(poll, answer))) return { outcome: POLL_OUTCOME.FAILED, code }
      noteSent(poll, answer)
      return { outcome: POLL_OUTCOME.SAVED, xp: 0 }
    }
  }

  /** Turn the window that opens to this poll, or to none. */
  function pointAt(pollId) {
    pointed.value = Number(pollId) || null
  }

  return { polls, pointed, pointAt, adopt, refresh, ownAnswer, choiceOf, edit, send }
}
