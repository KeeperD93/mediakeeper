const FROM_MEDIA_SERVER = '/api/emby/'

/** The same picture, for where it fills a scene: one of the media server otherwise comes at the size of a card. */
export function largePicture(url) {
  if (!url?.startsWith(FROM_MEDIA_SERVER)) return url
  return `${url}${url.includes('?') ? '&' : '?'}large=true`
}
