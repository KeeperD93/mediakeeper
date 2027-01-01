/** What the portal lacks until an administrator gives it, as the server names it. */
export const PORTAL_SETUP = Object.freeze({
  TMDB_KEY: 'tmdb_key',
  COUNTRY: 'country',
} as const)

export type PortalSetup = (typeof PORTAL_SETUP)[keyof typeof PORTAL_SETUP]

/** What an administrator reads of each, and where to give it. */
export const PORTAL_SETUP_STEPS = Object.freeze({
  [PORTAL_SETUP.TMDB_KEY]: {
    textKey: 'portal.setup.tmdbKey',
    openKey: 'portal.setup.addTmdbKey',
    to: { path: '/settings', query: { tab: 'config' } },
  },
  [PORTAL_SETUP.COUNTRY]: {
    textKey: 'portal.setup.country',
    openKey: 'portal.setup.pickCountry',
    to: { path: '/admin/portal', query: { tab: 'settings' } },
  },
})
