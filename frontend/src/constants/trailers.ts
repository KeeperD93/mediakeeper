/**
 * Trailer provenance.
 *
 * `emby`    — local trailer strm/file served through the Emby proxy.
 * `youtube` — YouTube embed fetched via TMDB's `videos` endpoint.
 * `vimeo`   — Vimeo embed fetched via TMDB's `videos` endpoint.
 * `tracked` — MediaKeeper-tracked upcoming release (pre-Emby availability).
 */
export const TRAILER_SOURCE = Object.freeze({
  EMBY: 'emby',
  YOUTUBE: 'youtube',
  VIMEO: 'vimeo',
  TRACKED: 'tracked',
} as const)

/** Where the embeds of YouTube come from: the only one of its addresses that the pages may frame. */
export const YOUTUBE_EMBED_ORIGIN = 'https://www.youtube-nocookie.com'

export type TrailerSource = (typeof TRAILER_SOURCE)[keyof typeof TRAILER_SOURCE]
