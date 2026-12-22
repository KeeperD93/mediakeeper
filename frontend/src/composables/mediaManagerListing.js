import { apiGet } from './mediaManagerState'
import { FILE_TYPE } from '@/constants/mediaManager'

/** One folder of a tab, as the server lists it. */
export function fetchListing(cat, sub = '') {
  return apiGet(`/api/media/files/${cat}` + (sub ? `?subpath=${encodeURIComponent(sub)}` : ''))
}

/** Every file under a folder and its sub-folders; ``stopped`` cuts the walk short. */
export async function listFilesUnder(cat, sub, stopped = () => false) {
  const found = []
  if (stopped()) return found
  try {
    const data = await fetchListing(cat, sub)
    for (const item of Array.isArray(data) ? data : []) {
      if (item.type === FILE_TYPE.FILE) found.push(item)
      else found.push(...(await listFilesUnder(cat, `${sub}/${item.name}`, stopped)))
    }
  } catch (e) {
    console.error('[mediaManagerListing.listFilesUnder] failed to read a folder', e)
  }
  return found
}
