import { answerLost } from '@/utils/lostAnswer'
import { resolveScopedError } from './useApi'

const ERROR_SCOPE = 'mediaManager.errors'

/**
 * The media manager's text for a failure. A code may carry a detail after it
 * (``category_already_exists: Films``): only the code has a text. Anything
 * without one (a status, the browser's own message) gets the general text.
 */
export function mediaManagerErrorMessage(code?: string | null): string {
  return resolveScopedError(ERROR_SCOPE, code?.split(':')[0], `${ERROR_SCOPE}.failed`)
}

/**
 * Whether the answer was lost on the way: a proxy that waited too long gives up, often with a page
 * of its own, which is no JSON. What was asked for may be done all the same.
 */
export function isAnswerLost(err?: Error): boolean {
  return answerLost(err) || err?.name === 'SyntaxError'
}

/** The text for a request that threw. */
export function mediaManagerFailureMessage(err?: Error): string {
  return mediaManagerErrorMessage(isAnswerLost(err) ? 'no_answer' : err?.message)
}
