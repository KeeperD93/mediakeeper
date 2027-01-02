/** The words a model is made of. The server knows them in English, a page shows them in its language. */
export const SERIES_WORDS = [
  'title',
  'year',
  'season',
  'episode',
  'name',
  'quality',
  'audio',
  'date',
]
export const MOVIE_WORDS = ['title', 'year', 'quality', 'audio']

const WORD_RE = /\{([^{}]+)\}/g

/** The model with its words in the language of the page: ``{titre} - S{saison}E{épisode}``. */
export const toShown = (model, t) =>
  model.replace(WORD_RE, (whole, word) =>
    SERIES_WORDS.includes(word) ? `{${t(`fileManager.model.words.${word}`)}}` : whole,
  )

/** The same as the server reads it. A word of another language, or a mistake, is left as it was typed. */
export function toKept(shown, t) {
  const known = new Map(
    SERIES_WORDS.map(word => [t(`fileManager.model.words.${word}`).toLowerCase(), word]),
  )
  return shown.replace(WORD_RE, (whole, word) => {
    const found = known.get(word.trim().toLowerCase())
    return found ? `{${found}}` : whole
  })
}

/** What a model gives, on a made-up title: to see it before it is used. */
export function exampleOf({ series, movie, digits }, isSeries, t) {
  const values = {
    title: t(isSeries ? 'fileManager.model.example.series' : 'fileManager.model.example.movie'),
    year: '2019',
    season: '01',
    episode: '5'.padStart(digits, '0'),
    name: t('fileManager.model.example.name'),
    quality: '1080p',
    audio: 'VOSTFR',
    date: '2019-03-01',
  }
  return (isSeries ? series : movie).replace(WORD_RE, (whole, word) => values[word] ?? whole)
}
