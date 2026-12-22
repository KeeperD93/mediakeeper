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
