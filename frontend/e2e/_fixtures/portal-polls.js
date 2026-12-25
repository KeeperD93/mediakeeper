// Polls as the server describes them (`GET /api/portal/polls`), with fictional content.

const HOUR = 3600e3
const pad = n => String(n).padStart(2, '0')
/** A wall time without a zone, as the server sends the end on its own clock. */
const wallTime = date =>
  `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}T18:30:00`

/** Open for two more days, two answers, names on show, unless told otherwise. */
export function aPoll(changes = {}) {
  const end = new Date(Date.now() + 49 * HOUR)
  return {
    id: 7,
    question: 'Which movie?',
    description: null,
    options: ['Comedy', 'Drama'],
    free_text: false,
    multiple: false,
    anonymous: false,
    results_visible: true,
    names_visible: true,
    revision: 1,
    open: true,
    ends_at: end.toISOString(),
    ends_local: wallTime(end),
    voters: 3,
    votes: [2, 1],
    leading: [0],
    shows_names: true,
    ...changes,
  }
}
