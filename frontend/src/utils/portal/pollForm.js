import { POLL_AUDIENCE, POLL_MIN_OPTIONS } from '@/constants/polls'

const WEEK_IN_HOURS = 168
const RESULT_DAYS_AT_FIRST = 7

let lastId = 0

/** An answer to choose, as the form edits it. */
export const newOption = (text = '') => ({ id: ++lastId, text })

/** What the form opens on: a blank poll, or the words of the one to correct. */
export function formOf(poll) {
  return {
    question: poll?.question ?? '',
    description: poll?.description ?? '',
    written: poll ? !poll.options.length : false,
    options: poll?.options.length
      ? poll.options.map(newOption)
      : Array.from({ length: POLL_MIN_OPTIONS }, () => newOption()),
    multiple: poll?.multiple ?? false,
    other: poll ? poll.free_text : false,
    hours: WEEK_IN_HOURS,
    audience: POLL_AUDIENCE.EVERYONE,
    anonymous: false,
    visible: true,
    named: true,
    resultDays: RESULT_DAYS_AT_FIRST,
  }
}

/**
 * What the form sends: the words of the poll, then its settings when it is new, or the
 * revision that was read when it is corrected. Lines left blank are no answers.
 */
export function contentOf(form, poll) {
  const words = {
    question: form.question.trim(),
    description: form.description.trim() || null,
    options: form.written ? [] : form.options.map(option => option.text.trim()).filter(Boolean),
    free_text: form.written || form.other,
    multiple: !form.written && form.multiple,
  }
  if (poll) return { ...words, revision: poll.revision }
  return {
    ...words,
    hours: form.hours,
    audience: form.audience,
    anonymous: form.anonymous,
    results_visible: form.visible,
    names_visible: form.visible && !form.anonymous && form.named,
    result_days: form.visible ? form.resultDays : null,
  }
}
