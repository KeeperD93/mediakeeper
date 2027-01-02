/** The languages titles can be looked up in, and the words each names a season folder and an
 * episode without a title with. */
export const TMDB_LANGS = [
  {
    code: 'fr-FR',
    flag: '🇫🇷',
    label: 'French',
    hint: 'Titles and episodes in French',
    season: 'Saison',
    episode: 'Épisode',
    tags: ['MULTI', 'VOSTFR', 'VFF', 'VFI', 'VO', 'VOSTA'],
  },
  {
    code: 'en-US',
    flag: '🇺🇸',
    label: 'English',
    hint: 'Titles and episodes in English',
    season: 'Season',
    episode: 'Episode',
    tags: ['MULTI', 'DUBBED', 'SUB', 'VO'],
  },
  {
    code: 'de-DE',
    flag: '🇩🇪',
    label: 'German',
    hint: 'Titles and episodes in German',
    season: 'Staffel',
    episode: 'Folge',
    tags: ['MULTI', 'DUBBED', 'SUB', 'OV'],
  },
  {
    code: 'es-ES',
    flag: '🇪🇸',
    label: 'Spanish',
    hint: 'Titles and episodes in Spanish',
    season: 'Temporada',
    episode: 'Episodio',
    tags: ['MULTI', 'VOSE', 'CAST', 'VO'],
  },
  {
    code: 'it-IT',
    flag: '🇮🇹',
    label: 'Italian',
    hint: 'Titles and episodes in Italian',
    season: 'Stagione',
    episode: 'Episodio',
    tags: ['MULTI', 'DUBBED', 'SUB', 'OV'],
  },
  {
    code: 'pt-BR',
    flag: '🇧🇷',
    label: 'Portuguese',
    hint: 'Titles and episodes in Portuguese',
    season: 'Temporada',
    episode: 'Episódio',
    tags: ['MULTI', 'DUBLADO', 'LEG', 'VO'],
  },
  {
    code: 'ja-JP',
    flag: '🇯🇵',
    label: 'Japanese',
    hint: 'Titles and episodes in Japanese',
    season: 'Season',
    episode: 'Episode',
    tags: ['MULTI', 'VOSTFR', 'VOSTA', 'RAW'],
  },
]

/** Every word a season folder may already bear, for a pattern. */
export const SEASON_WORDS = [...new Set(TMDB_LANGS.map(lang => lang.season))].join('|')

/** The words a file announces its episode with in those languages, for a pattern. */
export const EPISODE_WORDS = '[eé]pisodes?|epis[oó]dio|folge|cap[ií]tulo|[eé]p'
