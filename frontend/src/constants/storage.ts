/**
 * Browser-storage keys, centralized so the same literal is never recopied
 * (LoginView, useAuth and apiClient for the session; screens for their
 * remembered choices).
 */
export const STORAGE_KEYS = Object.freeze({
  /** sessionStorage — set on logout; shows the "logged out" banner on /login. */
  JUST_LOGGED_OUT: 'mk_just_logged_out',
  /** sessionStorage — set on 401/expiry; shows the "session expired" banner. */
  SESSION_EXPIRED: 'mk_session_expired',
  /** localStorage — username remembered for the "remember me" prefill. */
  SAVED_USERNAME: 'mediakeeper_saved_username',
  /** localStorage — who signed out here with their notifications on, as opaque marks. */
  PUSH_PAUSED: 'mk_push_paused',
  /** localStorage — the requests queue's "hide available" switch, per browser. */
  ADMIN_REQUESTS_HIDE_AVAILABLE: 'mk_admin_requests_hide_available',
  /** localStorage — the new version whose release notes were opened from here. */
  UPDATE_SEEN: 'mk_update_seen',
  /** localStorage — trophies the profile had celebrated: the server keeps it now, only removed. */
  OLD_SHOWN_TROPHIES: 'portal_shown_trophy_unlocks_v1',
  /** localStorage — followed by an account: the key that proves its anonymous poll answers. */
  POLL_KEY: 'mk_poll_key',
  /** localStorage — followed by an account and an item: a news text not published yet. */
  NEWS_DRAFT: 'mk_news_draft',
} as const)

export type StorageKey = (typeof STORAGE_KEYS)[keyof typeof STORAGE_KEYS]
