/** What a trophy that counts different things has counted so far, in the reader's words. */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useGenreData } from '@/composables/portal/useGenreData'
import { TROPHY_DETAILS } from '@/constants/achievements'
import { capitalize, formatLanguage } from '@/utils/formatIntlLabel'

// TMDB numbers these apart from the genre of the movies that bears the same name, and so does the trophy.
const SERIES_GENRES = new Set([10759, 10765])
const SCOPE = 'portal.profile.trophyDetails'

export function useTrophyDetails() {
  const { t, locale } = useI18n()
  const { apiGet } = useApi()
  const { genreName } = useGenreData(ref([]), ref([]))
  const details = ref(null)
  const failed = ref(false)

  async function load(trophyId) {
    failed.value = false
    try {
      details.value = await apiGet(`/api/portal/achievements/${trophyId}/details`)
    } catch (e) {
      console.error('[useTrophyDetails.load]', e)
      failed.value = true
    }
  }

  function nameOfGenre(genre) {
    if (typeof genre === 'string') return capitalize(genre) // one TMDB does not number
    const name = genreName(genre)
    return SERIES_GENRES.has(genre) ? t(`${SCOPE}.seriesGenre`, { genre: name }) : name
  }

  const NAMED = {
    [TROPHY_DETAILS.LANGUAGES]: code => formatLanguage(code, locale.value),
    [TROPHY_DETAILS.GENRES]: nameOfGenre,
    [TROPHY_DETAILS.DECADES]: decade => t(`${SCOPE}.decade`, { decade }),
    [TROPHY_DETAILS.LIBRARIES]: name => name,
  }

  /** In the order one looks for them: the decades as they came, the rest by name. */
  const names = computed(() => {
    if (!details.value) return []
    const { kind, counted } = details.value
    if (kind === TROPHY_DETAILS.DECADES) return [...counted].sort((a, b) => a - b).map(NAMED[kind])
    return counted.map(NAMED[kind]).sort((a, b) => a.localeCompare(b, locale.value))
  })

  return { details, failed, names, load }
}
