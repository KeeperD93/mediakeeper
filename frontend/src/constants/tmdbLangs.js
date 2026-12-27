/** The languages titles can be looked up in, and the word each names a season folder with. */
export const TMDB_LANGS = [
  {
    code: 'fr-FR',
    flag: '🇫🇷',
    label: 'French',
    hint: 'Titles and episodes in French',
    season: 'Saison',
    tags: ['MULTI', 'VOSTFR', 'VFF', 'VFI', 'VO', 'VOSTA'],
  },
  {
    code: 'en-US',
    flag: '🇺🇸',
    label: 'English',
    hint: 'Titles and episodes in English',
    season: 'Season',
    tags: ['MULTI', 'DUBBED', 'SUB', 'VO'],
  },
  {
    code: 'de-DE',
    flag: '🇩🇪',
    label: 'German',
    hint: 'Titles and episodes in German',
    season: 'Staffel',
    tags: ['MULTI', 'DUBBED', 'SUB', 'OV'],
  },
  {
    code: 'es-ES',
    flag: '🇪🇸',
    label: 'Spanish',
    hint: 'Titles and episodes in Spanish',
    season: 'Temporada',
    tags: ['MULTI', 'VOSE', 'CAST', 'VO'],
  },
  {
    code: 'it-IT',
    flag: '🇮🇹',
    label: 'Italian',
    hint: 'Titles and episodes in Italian',
    season: 'Stagione',
    tags: ['MULTI', 'DUBBED', 'SUB', 'OV'],
  },
  {
    code: 'pt-BR',
    flag: '🇧🇷',
    label: 'Portuguese',
    hint: 'Titles and episodes in Portuguese',
    season: 'Temporada',
    tags: ['MULTI', 'DUBLADO', 'LEG', 'VO'],
  },
  {
    code: 'ja-JP',
    flag: '🇯🇵',
    label: 'Japanese',
    hint: 'Titles and episodes in Japanese',
    season: 'Season',
    tags: ['MULTI', 'VOSTFR', 'VOSTA', 'RAW'],
  },
]

/** Every word a season folder may already bear, for a pattern. */
export const SEASON_WORDS = [...new Set(TMDB_LANGS.map(lang => lang.season))].join('|')

/** Every word a file may announce its episode with in those languages, for a pattern. */
export const EPISODE_WORDS = '[eé]pisodes?|epis[oó]dio|folge|cap[ií]tulo|[eé]p'
