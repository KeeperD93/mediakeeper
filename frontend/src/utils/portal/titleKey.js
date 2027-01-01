import { MEDIA_TYPE } from '@/constants/media'

/** What names a title: TMDB numbers movies and series apart, so a number alone may name one of each. */
export const titleKey = item => `${item.media_type || MEDIA_TYPE.MOVIE}:${item.tmdb_id || item.id}`
