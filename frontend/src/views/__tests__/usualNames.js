/** What the server answers to ``naming/write`` while nobody changed how files are named. */
const two = number => String(number).padStart(2, '0')

export function usualNames({ files }) {
  return {
    names: files.map(({ is_series, title, year, season, episode, name, current }) => {
      const extension = current.slice(current.lastIndexOf('.'))
      if (!is_series) return `${title}${year ? ` (${year})` : ''}${extension}`
      return `${title} - S${two(season)}E${two(episode)} - ${name}${extension}`
    }),
  }
}

export const NAMING = {
  language: '',
  digits: 2,
  series: '{title} - S{season}E{episode} - {name}',
  movie: '{title} ({year})',
  rules: [],
  saved: [],
}
