import { computed } from 'vue'
import {
  apiGet,
  apiFetch,
  showToast,
  _t,
  CATS,
  catsLoaded,
  activeCat,
  subPath,
  files,
  filtered,
  checked,
  loading,
  hiddenCount,
  listError,
  filterQuery,
  sortMode,
  expandedFolders,
  expandedMode,
  tags,
  selectedTmdb,
  tmdbResults,
  seasons,
  currentSeason,
  showSeasonPanel,
  newNames,
  naming,
  multiCatMode,
  namingIssues,
  analysisActive,
  newFileThresholdMs,
  modalRenameFolderShow,
  modalFolders,
  _autoSearchState,
} from './mediaManagerState'
import { fetchListing, listInside } from './mediaManagerListing'
import { titleFolder, titleOf } from './mediaManagerEpisodes'
import { baseName, cleanName, detectSeasonNum } from './mediaManagerHelpers'
import { stopNaming, takeTurn } from './mediaManagerTurns'
import { mediaManagerErrorMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'
import { byName } from '@/utils/byName'

// ─── CATEGORIES ───
let _lastCategories = 0
export async function loadCategories() {
  const request = ++_lastCategories
  try {
    const data = await apiGet('/api/media/categories')
    // The page was left and opened again: this answer would take the user back.
    if (request !== _lastCategories) return
    if (Array.isArray(data) && data.length) {
      CATS.value = data
      catsLoaded.value = true
      // Always open on the leftmost tab, at its root: this state is module-scoped
      // and would otherwise keep the previous place across remounts.
      activeCat.value = data[0].key
      subPath.value = ''
      multiCatMode.value = false
    }
  } catch {
    /* silent: categories fallback to existing state */
  }
}
export async function addCategory(label, path) {
  try {
    const res = await apiFetch('/api/media/categories', {
      method: 'POST',
      body: JSON.stringify({ label, path }),
    })
    const data = await res.json()
    if (data.error) {
      console.error('[mediaManagerNavigation.addCategory] backend error', data.error)
      showToast(mediaManagerErrorMessage(data.error), TOAST_TYPE.ERR)
      return false
    }
    if (data.categories) CATS.value = data.categories
    return true
  } catch {
    showToast(_t('common.networkError'), TOAST_TYPE.ERR)
    return false
  }
}
export async function removeCategory(key) {
  try {
    const res = await apiFetch(`/api/media/categories/${key}`, { method: 'DELETE' })
    const data = await res.json()
    if (data.error) {
      console.error('[mediaManagerNavigation.removeCategory] backend error', data.error)
      showToast(mediaManagerErrorMessage(data.error), TOAST_TYPE.ERR)
      return false
    }
    if (data.categories) CATS.value = data.categories
    if (activeCat.value === key && CATS.value.length) setCat(CATS.value[0].key)
    return true
  } catch {
    showToast(_t('common.networkError'), TOAST_TYPE.ERR)
    return false
  }
}
export async function reorderCategories(orderedKeys) {
  const snapshot = CATS.value
  // Optimistic: reflect the new order immediately; revert if the save fails.
  const byKey = new Map(snapshot.map(c => [c.key, c]))
  CATS.value = orderedKeys.map(k => byKey.get(k)).filter(Boolean)
  try {
    const res = await apiFetch('/api/media/categories/order', {
      method: 'PUT',
      body: JSON.stringify({ keys: orderedKeys }),
    })
    const data = await res.json()
    if (data.error) {
      console.error('[mediaManagerNavigation.reorderCategories] backend error', data.error)
      showToast(mediaManagerErrorMessage(data.error), TOAST_TYPE.ERR)
      CATS.value = snapshot
      return false
    }
    if (data.categories) CATS.value = data.categories
    return true
  } catch {
    showToast(_t('common.networkError'), TOAST_TYPE.ERR)
    CATS.value = snapshot
    return false
  }
}

// ─── COMPUTED ───
export const breadcrumbs = computed(() =>
  subPath.value ? subPath.value.split('/').filter(Boolean) : [],
)
export const fileCount = computed(() => ({
  dirs: filtered.value.filter(f => f.type === FILE_TYPE.FOLDER).length,
  vids: filtered.value.filter(f => f.type === FILE_TYPE.FILE).length,
}))
export const checkedFiles = computed(() =>
  [...checked.value].map(i => filtered.value[i]).filter(f => f?.type === FILE_TYPE.FILE),
)
export const checkedDirs = computed(() =>
  [...checked.value].map(i => filtered.value[i]).filter(f => f?.type === FILE_TYPE.FOLDER),
)
export const hasChecked = computed(() => checked.value.size > 0)
export const newFilesCount = computed(() => {
  const now = Date.now()
  return filtered.value.filter(
    f => f.type === FILE_TYPE.FILE && f.mtime && now - f.mtime * 1000 < newFileThresholdMs,
  ).length
})

// ─── NAVIGATION ───
/**
 * The folder ``sub`` is now at ``newPath``: the page follows if it still shows
 * it. The server may have written the name otherwise than it was typed.
 */
export function followRename(cat, sub, newPath) {
  if (multiCatMode.value || activeCat.value !== cat || subPath.value !== sub) return
  subPath.value = [...sub.split('/').slice(0, -1), baseName(newPath)].join('/')
}

// What belongs to the place shown goes with it, at once and before the next one
// answers: nothing of it can be ticked, named or deleted from there. A season
// added without a file belongs to none: it waits for its folder to be opened.
function _forget(keepsSeries = false) {
  if (!keepsSeries) _forgetTitle()
  if (naming.value?.forFiles) stopNaming()
  files.value = []
  filtered.value = []
  hiddenCount.value = 0
  checked.value = new Set()
  newNames.value = newNames.value.filter(n => !n.path)
  expandedFolders.value = []
}

// The title found, or still being searched for, is that of the rows ticked or of the folder before.
function _forgetTitle() {
  takeTurn('search')
  selectedTmdb.value = null
  tmdbResults.value = []
  showSeasonPanel.value = false
}

// "Season 2", or an episode, ticked or opened under the series chosen: still that one.
function _isOfSeries(row) {
  if (selectedTmdb.value?.type !== 'tv') return false
  return ['', cleanName(titleFolder(subPath.value) ?? '')].includes(titleOf(row))
}

function _showSeasonOf(row) {
  const season = row.type === FILE_TYPE.FOLDER ? detectSeasonNum(row.name) : null
  if (seasons.value.some(s => s.number === season)) currentSeason.value = season
}

/** The windows about the place shown close with the page: it opens elsewhere next time. */
export function leavePage() {
  _forget()
  modalRenameFolderShow.value = false
  modalFolders.value.show = false
}

function _open(sub, keepsSeries = false) {
  subPath.value = sub
  _forget(keepsSeries)
  _autoSearchState.dirChangePending = true
  loadFiles()
}
export function setCat(key) {
  activeCat.value = key
  multiCatMode.value = false
  namingIssues.value = {}
  analysisActive.value = false
  _open('')
}
export function enterDir(dir) {
  // From "All", the folder opens in the tab it belongs to.
  if (multiCatMode.value) activeCat.value = dir._cat
  multiCatMode.value = false
  const keepsSeries = _isOfSeries(dir)
  if (keepsSeries) _showSeasonOf(dir)
  _open(subPath.value ? `${subPath.value}/${dir.name}` : dir.name, keepsSeries)
}
export function navRoot() {
  _open('')
}
export function navTo(idx) {
  _open(breadcrumbs.value.slice(0, idx + 1).join('/'))
}
export function navBack() {
  if (subPath.value) _open(breadcrumbs.value.slice(0, -1).join('/'))
}
export function toggleMultiCat() {
  multiCatMode.value = !multiCatMode.value
  _open('')
}

// ─── CHARGEMENT FICHIERS ───
// Lazy registration for autoSearch to avoid circular deps with tmdb module.
let _autoSearchFn = null
export function _registerAutoSearch(fn) {
  _autoSearchFn = fn
}

async function _listEveryTab() {
  const every = { items: [], hidden: 0, unreadable: [] }
  let failure
  for (const cat of CATS.value) {
    try {
      const { items, hidden } = await fetchListing(cat.key)
      items.forEach(f => every.items.push({ ...f, _cat: cat.key, _catLabel: cat.label }))
      every.hidden += hidden
    } catch (e) {
      console.error('[mediaManagerNavigation.listEveryTab] failed to read a tab', e)
      every.unreadable.push(cat.label)
      failure = e
    }
  }
  if (failure && !every.items.length) throw failure
  return every
}

// What the list shows: the files of the folders opened together, every tab at once, or one folder.
async function _listShown() {
  if (expandedMode.value) {
    const folders = expandedFolders.value
    const { files: inside, hidden, unreadable } = await listInside(folders)
    if (inside.length && !unreadable) return { items: inside, hidden }
    // Emptied, or one of them has another name by now: back to the folder they are in.
    if (expandedFolders.value === folders) expandedFolders.value = []
  }
  return multiCatMode.value ? _listEveryTab() : fetchListing(activeCat.value, subPath.value)
}

// Only the last list asked for is shown: an earlier one, answering late, is
// that of another tab or folder.
let _lastRequest = 0

/** Read again what the list shows. */
export async function loadFiles() {
  const request = ++_lastRequest
  loading.value = true
  // The rows are hidden from now on: nothing may stay ticked behind.
  checked.value = new Set()
  let listed = { items: [], hidden: 0 }
  let failure = null
  try {
    listed = await _listShown()
    await loadTags()
  } catch (e) {
    console.error('[mediaManagerNavigation.loadFiles] folder not listed', e)
    failure = mediaManagerErrorMessage(e?.message)
  }
  if (request !== _lastRequest) return
  files.value = listed.items
  hiddenCount.value = listed.hidden
  listError.value = failure
  if (listed.unreadable?.length)
    showToast(
      _t('mediaManager.tabsUnreadable', { names: listed.unreadable.join(', ') }),
      TOAST_TYPE.ERR,
      8000,
    )
  filterQuery.value = ''
  applyFilter()
  _autoSearchState.dirChangePending = false
  if (failure === null) _autoSearchFn?.()
  loading.value = false
}

/**
 * Takes what was deleted out of the list, the rest staying where it is: read again, a long list
 * goes back to its top. The names made for those files go too.
 */
export function takeOut(paths) {
  const stays = f => !paths.has(f.path)
  const ticked = new Set([...checked.value].map(i => filtered.value[i]))
  files.value = files.value.filter(stays)
  filtered.value = filtered.value.filter(stays)
  checked.value = new Set(filtered.value.flatMap((f, i) => (ticked.has(f) ? [i] : [])))
  const inside = [...paths].map(path => `${path}/`)
  newNames.value = newNames.value.filter(
    n => stays(n) && !inside.some(folder => n.path.startsWith(folder)),
  )
  // A list already on its way may still hold them.
  if (loading.value || !filtered.value.length) loadFiles()
}

export async function loadTags() {
  try {
    const data = await apiGet('/api/media/tags')
    tags.value = data || {}
  } catch {
    tags.value = {}
  }
}

// Updates a renamed file in place so it keeps its current row.
// A full loadFiles() re-applies the alphabetical sort and pops the
// renamed file to the top whenever its new (cleaner) name compares
// lower than its messy siblings — surprising the user mid-batch.
export function applyRenameInPlace(oldPath, newPath) {
  // New arrays, so that the row on screen follows: its old name may already be
  // that of another file of the batch.
  // ``origin`` tells the file from another one that took its name in the batch.
  const renamed = f =>
    f.path === oldPath ? { ...f, name: baseName(newPath), path: newPath, origin: f.origin ?? f } : f
  files.value = files.value.map(renamed)
  filtered.value = filtered.value.map(renamed)
  if (namingIssues.value[oldPath]) {
    const next = { ...namingIssues.value }
    delete next[oldPath]
    namingIssues.value = next
  }
}

export async function saveTags(newTagsObj) {
  try {
    await apiFetch('/api/media/tags', {
      method: 'POST',
      body: JSON.stringify({ tags: newTagsObj }),
    })
    Object.assign(tags.value, newTagsObj)
  } catch (e) {
    console.error('[mediaManagerNavigation.saveTags] failed to save tags', e)
  }
}

// ─── FILTRE / TRI ───
export function applyFilter() {
  let list = [...files.value]
  if (filterQuery.value) {
    const q = filterQuery.value.toLowerCase()
    list = list.filter(f => f.name.toLowerCase().includes(q))
  }
  const dirs = list.filter(f => f.type === FILE_TYPE.FOLDER)
  const fls = list.filter(f => f.type === FILE_TYPE.FILE)
  // Files of several folders go by folder first.
  const nameOf = f => (expandedMode.value ? f.path : f.name)
  const cmp = (a, b) => {
    if (analysisActive.value) {
      const aIssue = namingIssues.value[a.path] ? 1 : 0
      const bIssue = namingIssues.value[b.path] ? 1 : 0
      if (aIssue !== bIssue) return bIssue - aIssue
    }
    if (sortMode.value === 'name-asc') return byName(nameOf(a), nameOf(b))
    if (sortMode.value === 'name-desc') return byName(nameOf(b), nameOf(a))
    if (sortMode.value === 'size-asc') return (a.size || 0) - (b.size || 0)
    if (sortMode.value === 'size-desc') return (b.size || 0) - (a.size || 0)
    return 0
  }
  dirs.sort(cmp)
  fls.sort(cmp)
  filtered.value = [...dirs, ...fls]
  checked.value = new Set()
}
export function sortLeft(mode) {
  sortMode.value = mode
  applyFilter()
}

// ─── SELECTION ───
export function toggleCheck(idx) {
  const s = new Set(checked.value)
  if (s.has(idx)) s.delete(idx)
  else s.add(idx)
  checked.value = s
  const row = filtered.value[idx]
  if (!_isOfSeries(row)) _forgetTitle()
  // "All seasons" was chosen by hand: a folder ticked does not take it back.
  else if (s.has(idx) && currentSeason.value !== null) _showSeasonOf(row)
  _autoSearchFn?.()
}
export function toggleAll(val) {
  checked.value = val ? new Set(filtered.value.map((_, i) => i)) : new Set()
  _autoSearchFn?.()
}

export function getFileCat(f) {
  if (f.type === FILE_TYPE.FOLDER) return null
  return f._category || tags.value[f.name] || null
}

// ─── EMBY ───
export async function refreshEmby() {
  try {
    const res = await apiFetch('/api/emby/refresh', { method: 'POST' })
    const data = await res.json()
    if (data.error) {
      console.error('[mediaManagerNavigation.refreshEmby] backend error', data.error)
      showToast(_t('common.apiError.unknown', { status: '' }), TOAST_TYPE.ERR)
    } else showToast(_t('mediaManager.embyScanStarted'), TOAST_TYPE.OK)
  } catch {
    showToast(_t('common.networkError'), TOAST_TYPE.ERR)
  }
}
