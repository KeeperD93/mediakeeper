import { apiGet, apiPost, _t } from './mediaManagerState'
import { FILE_TYPE } from '@/constants/mediaManager'

/**
 * One folder of a tab, as the server lists it: its ``items``, and in ``hidden``
 * how many it leaves out. Fails with the server's code when it could not be read.
 */
export async function fetchListing(cat, sub = '') {
  const data = await apiGet(
    `/api/media/files/${cat}` + (sub ? `?subpath=${encodeURIComponent(sub)}` : ''),
  )
  if (!Array.isArray(data?.items)) throw new Error(data?.error)
  return data
}

/**
 * Adds to ``found`` every file under a folder and its sub-folders, what the
 * lists leave out and the folders that could not be read. ``stopped`` cuts the
 * walk short.
 */
export async function collectFiles(found, cat, sub, stopped = () => false) {
  if (stopped()) return
  try {
    const { items, hidden } = await fetchListing(cat, sub)
    found.hidden += hidden
    for (const item of items) {
      if (item.type === FILE_TYPE.FILE) found.files.push(item)
      else await collectFiles(found, cat, `${sub}/${item.name}`, stopped)
    }
  } catch (e) {
    console.error('[mediaManagerListing.collectFiles] failed to read a folder', e)
    found.unreadable++
  }
}

/** Every file of these folders, as [tab, place in it], with what the lists leave out. */
export async function listInside(folders, stopped) {
  const found = { files: [], hidden: 0, unreadable: 0 }
  for (const [cat, sub] of folders) await collectFiles(found, cat, sub, stopped)
  return found
}

/**
 * What these folders hold: ``files``, unknown when they could not be counted,
 * and a ``sentence`` for the question about them, since the list shows neither
 * their inside nor every kind of file. Never fails.
 */
export async function countContents(paths) {
  try {
    const { files, hidden, links, complete } = await apiPost('/api/media/folder-contents', {
      paths,
    })
    const said = []
    if (links !== paths.length)
      said.push(
        _t(
          hidden ? 'mediaManager.folderContentsHidden' : 'mediaManager.folderContents',
          { count: files, hidden },
          files,
        ),
      )
    if (links) said.push(_t('mediaManager.folderLinks', { count: links }, links))
    if (!complete) said.push(_t('mediaManager.folderContentsPartial'))
    return { files, sentence: said.join(' ') }
  } catch (e) {
    console.error('[mediaManagerListing.countContents] folders not counted', e)
    return { sentence: _t('mediaManager.folderContentsUnknown') }
  }
}
