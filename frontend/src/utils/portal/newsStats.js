import { NEWS_STATE } from '@/constants/newsActivity'

/** How many members reacted to a news item, whichever smiley they left. */
export const reactionsOf = stats =>
  Object.values(stats.reactions).reduce((total, count) => total + count, 0)

/** Whether a news item is still to come out, or over. Null while it is on show. */
export function newsState({ start_at: start, end_at: end }, now = Date.now()) {
  if (start && Date.parse(start) > now) return NEWS_STATE.SCHEDULED
  if (end && Date.parse(end) <= now) return NEWS_STATE.EXPIRED
  return null
}
