import { POLL_LONG_OPTION } from '@/constants/polls'
import { localizedDateTime } from '@/utils/datetime'
import { timeLeft } from '@/utils/portal/dailyDigest'

/** A poll with nothing to choose from: each member writes their own answer. */
export const isWrittenPoll = poll => !poll.options.length

/** One answer at least does not fit beside another. */
export const isLongPoll = poll => poll.options.some(label => label.length > POLL_LONG_OPTION)

/** Where the answer to write stands: right after the last one to choose, -1 when there is none. */
export const placeToWrite = poll => (poll.free_text ? poll.options.length : -1)

/**
 * Who will see what, before anybody answers: the member reads it, and so does whoever writes
 * the poll. Watched as they move, votes without a name may still tell whose they are.
 */
export function privacyText(poll, t) {
  const { anonymous, results_visible: visible, names_visible: named } = poll
  const kind = isWrittenPoll(poll) ? 'written' : 'choice'
  let seen = 'hidden'
  if (anonymous) seen = visible ? 'anonymous' : 'anonymousHidden'
  else if (named) seen = 'named'
  else if (visible) seen = 'namesToAdmins'
  const said = t(`portal.polls.privacy.${kind}.${seen}`)
  return anonymous || seen === 'namesToAdmins' ? `${said} ${t('portal.polls.guessable')}` : said
}

/** What the number of answers of a poll counts: with several choices, a voter is more than a vote. */
export function countKey(poll) {
  if (isWrittenPoll(poll)) return 'portal.polls.count.answers'
  return poll.multiple ? 'portal.polls.count.voters' : 'portal.polls.count.votes'
}

/** The share of the voters who chose an answer, in whole percents. */
export const shareOf = (votes, voters) => (voters ? Math.round((votes / voters) * 100) : 0)

/** When a poll ends, on the clock of the server, the same for everybody, and how long is left. */
export function pollEnd(poll, now = Date.now()) {
  const { unit, n } = timeLeft(poll.ends_at, now)
  const end = new Date(`${poll.ends_local}Z`)
  return {
    date: localizedDateTime(end, {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: end.getUTCFullYear() === new Date(now).getFullYear() ? undefined : 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      timeZone: 'UTC',
    }),
    leftKey: `portal.dailyDigest.boost.left.${unit}`,
    left: n,
  }
}

/**
 * Each answer of a poll as a bar shows it, in the order they were asked. `unfolds`: names
 * or texts wait under it, which an anonymous poll only has for the answer to write.
 */
export function pollRows(poll, otherLabel) {
  const written = placeToWrite(poll)
  const labels = poll.free_text ? [...poll.options, otherLabel] : poll.options
  return labels.map((label, pick) => ({
    pick,
    label,
    votes: poll.votes[pick],
    share: shareOf(poll.votes[pick], poll.voters),
    leading: poll.leading.includes(pick),
    unfolds: poll.votes[pick] > 0 && (poll.shows_names || pick === written),
  }))
}
