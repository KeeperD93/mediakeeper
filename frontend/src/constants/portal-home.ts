/**
 * Static data powering the Portal home page:
 *   - `buildGenres(t)`   : the 12 genre cards (translated labels)
 *   - `PLATFORMS`        : the look of the 13 streaming platforms
 *
 * Kept separate from PortalHome.vue so the home component stays under
 * 300 lines and so the arrays can be consumed from admin tooling too.
 */

/**
 * Minimal translation callable compatible with vue-i18n's `t`. We keep it
 * narrow on purpose — this module only ever passes a single string key.
 */
type TranslateFn = (key: string) => string

export interface PortalGenre {
  key: string
  label: string
  color: string
}

export interface PortalPlatform {
  // The name the server knows it under, and the slug of its page.
  key: string
  label: string
  logo: string
  color: string
}

/**
 * 12 TMDB genres, ordered by global popularity (box-office + streaming
 * consumption data). Action and Comedy dominate worldwide, followed by
 * Drama and Thriller. Niche genres (Documentary, Mystery) sit at the
 * end so the first few cards the user sees hold the most content.
 */
export function buildGenres(t: TranslateFn): PortalGenre[] {
  return [
    { key: 'action', label: t('portal.genres.action'), color: 'rgba(239, 68, 68, 0.30)' },
    { key: 'comedie', label: t('portal.genres.comedie'), color: 'rgba(250, 204, 21, 0.30)' },
    { key: 'drame', label: t('portal.genres.drame'), color: 'rgba(99, 102, 241, 0.30)' },
    { key: 'thriller', label: t('portal.genres.thriller'), color: 'rgba(30, 41, 59, 0.55)' },
    { key: 'aventure', label: t('portal.genres.aventure'), color: 'rgba(34, 197, 94, 0.30)' },
    { key: 'horreur', label: t('portal.genres.horreur'), color: 'rgba(15, 23, 42, 0.55)' },
    {
      key: 'science-fiction',
      label: t('portal.genres.scienceFiction'),
      color: 'rgba(56, 189, 248, 0.30)',
    },
    { key: 'animation', label: t('portal.genres.animation'), color: 'rgba(236, 72, 153, 0.30)' },
    {
      key: 'fantastique',
      label: t('portal.genres.fantastique'),
      color: 'rgba(168, 85, 247, 0.30)',
    },
    { key: 'familial', label: t('portal.genres.familial'), color: 'rgba(251, 146, 60, 0.30)' },
    {
      key: 'documentaire',
      label: t('portal.genres.documentaire'),
      color: 'rgba(120, 113, 108, 0.35)',
    },
    { key: 'mystere', label: t('portal.genres.mystere'), color: 'rgba(79, 70, 229, 0.30)' },
  ]
}

/**
 * 13 streaming platforms in a single scrollable row, in this order. The server
 * knows their numbers on TMDB, and says which ones exist in the country of the
 * instance.
 *
 * All logos live under `/assets/icons/platforms/*.svg` (kebab-case) —
 * a dedicated directory separate from the generic icons (emby.svg,
 * tmdb.svg, mk-logo-128.png) to keep platform artwork contained.
 * All logos are monochrome dark-background variants, so no CSS colour
 * hack is needed in CategoryCards.
 */
export const PLATFORMS: readonly PortalPlatform[] = [
  {
    key: 'netflix',
    label: 'Netflix',
    logo: '/assets/icons/platforms/netflix.svg',
    color: 'rgba(229,9,20,0.25)',
  },
  {
    key: 'prime',
    label: 'Prime Video',
    logo: '/assets/icons/platforms/prime-video.svg',
    color: 'rgba(0,168,225,0.25)',
  },
  {
    key: 'disney',
    label: 'Disney+',
    logo: '/assets/icons/platforms/disney-plus.svg',
    color: 'rgba(17,60,207,0.25)',
  },
  {
    key: 'max',
    label: 'Max',
    logo: '/assets/icons/platforms/max.svg',
    color: 'rgba(89,49,150,0.25)',
  },
  {
    key: 'apple',
    label: 'Apple TV+',
    logo: '/assets/icons/platforms/apple-tv-plus.svg',
    color: 'rgba(100,100,100,0.25)',
  },
  {
    key: 'paramount',
    label: 'Paramount+',
    logo: '/assets/icons/platforms/paramount-plus.svg',
    color: 'rgba(0,100,210,0.25)',
  },
  {
    key: 'crunchyroll',
    label: 'Crunchyroll',
    logo: '/assets/icons/platforms/crunchyroll.svg',
    color: 'rgba(244,117,33,0.25)',
  },
  {
    key: 'adn',
    label: 'ADN',
    logo: '/assets/icons/platforms/adn.svg',
    color: 'rgba(255,221,51,0.25)',
  },
  {
    key: 'canal',
    label: 'Canal+',
    logo: '/assets/icons/platforms/canal-plus.svg',
    color: 'rgba(0,0,0,0.35)',
  },
  {
    key: 'arte',
    label: 'Arte',
    logo: '/assets/icons/platforms/arte.svg',
    color: 'rgba(236,26,51,0.25)',
  },
  {
    key: 'mubi',
    label: 'MUBI',
    logo: '/assets/icons/platforms/mubi.svg',
    color: 'rgba(30,40,60,0.35)',
  },
  {
    key: 'tf1plus',
    label: 'TF1+',
    logo: '/assets/icons/platforms/tf1-plus.svg',
    color: 'rgba(32,65,130,0.25)',
  },
  {
    key: 'hulu',
    label: 'Hulu',
    logo: '/assets/icons/platforms/hulu.svg',
    color: 'rgba(28,231,131,0.25)',
  },
]
