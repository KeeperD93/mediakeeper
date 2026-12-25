import { useApi } from '@/composables/useApi'
import { MEDIA_TYPE } from '@/constants/media'

const COLLECTION_URL = {
  [MEDIA_TYPE.TV]: '/api/portal/follows/series',
  [MEDIA_TYPE.MOVIE]: '/api/portal/follows/releases',
}

const titleUrl = ({ media_type, tmdb_id }) => `${COLLECTION_URL[media_type]}/${tmdb_id}`

/** What the member keeps an eye on: the series they follow, the films they wait for. */
export function useFollows() {
  const { apiGet, apiPost, apiDelete } = useApi()

  const fetchFollowed = async mediaType => (await apiGet(COLLECTION_URL[mediaType])).items

  const follow = media => apiPost(titleUrl(media))

  const unfollow = media => apiDelete(titleUrl(media))

  return { fetchFollowed, follow, unfollow }
}
