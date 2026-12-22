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
  filterQuery,
  sortMode,
  expandedMode,
  tags,
  selectedTmdb,
  tmdbResults,
  showSeasonPanel,
  newNames,
  multiCatMode,
  namingIssues,
  analysisActive,
  newFileThresholdMs,
  _autoSearchState,
} from './mediaManagerState'
import { fetchListing } from './mediaManagerListing'
import { mediaManagerErrorMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'
import { useConfirm } from '@/composables/useConfirm'

const mkConfirm = useConfirm()

// ─── CATEGORIES ───
export async function loadCategories() {
  try {
    const data = await apiGet('/api/media/categories')
    if (Array.isArray(data) && data.length) {
      CATS.value = data
      catsLoaded.value = true
      // Always open on the leftmost tab: activeCat is module-scoped and would
      // otherwise persist the previous tab across remounts.
      activeCat.value = data[0].key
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
/** Where the list is, for a request to know, once answered, whether it still is. */
export const shownPlace = computed(() =>
  [multiCatMode.value, activeCat.value, subPath.value].join('/'),
)

function _open(sub) {
  subPath.value = sub
  // Gone before the next place answers: nothing there can be ticked or deleted meanwhile.
  files.value = []
  filtered.value = []
  checked.value = new Set()
  expandedMode.value = false
  selectedTmdb.value = null
  tmdbResults.value = []
  showSeasonPanel.value = false
  _autoSearchState.dirChangePending = true
  loadFiles()
}
export function setCat(key) {
  activeCat.value = key
  newNames.value = []
  multiCatMode.value = false
  namingIssues.value = {}
  analysisActive.value = false
  _open('')
}
export function enterDir(name) {
  _open(subPath.value ? `${subPath.value}/${name}` : name)
}
export function navRoot() {
  newNames.value = []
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
  const all = []
  for (const cat of CATS.value) {
    try {
      const data = await fetchListing(cat.key)
      if (Array.isArray(data))
        data.forEach(f => all.push({ ...f, _cat: cat.key, _catLabel: cat.label }))
    } catch {
      /* silent: per-category fetch error skipped, others still load */
    }
  }
  return all
}

// Only the last list asked for is shown: an earlier one, answering late, is
// that of another tab or folder.
let _lastRequest = 0

/** Read again what the list shows: a folder of the tab, or every tab at once. */
export async function loadFiles() {
  const request = ++_lastRequest
  loading.value = true
  let listed = null
  try {
    const data = await (multiCatMode.value
      ? _listEveryTab()
      : fetchListing(activeCat.value, subPath.value))
    if (Array.isArray(data)) {
      await loadTags()
      listed = data
    }
  } catch {
    /* silent: shown as an empty folder */
  }
  if (request !== _lastRequest) return
  files.value = listed ?? []
  filterQuery.value = ''
  applyFilter()
  _autoSearchState.dirChangePending = false
  if (listed) _autoSearchFn?.()
  loading.value = false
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
export function applyRenameInPlace(oldPath, newName, newPath) {
  const now = Date.now() / 1000
  const target = newPath || oldPath.replace(/[^/]+$/, newName)
  const fIdx = files.value.findIndex(f => f.path === oldPath)
  if (fIdx !== -1)
    files.value[fIdx] = { ...files.value[fIdx], name: newName, path: target, mtime: now }
  const ftIdx = filtered.value.findIndex(f => f.path === oldPath)
  if (ftIdx !== -1)
    filtered.value[ftIdx] = { ...filtered.value[ftIdx], name: newName, path: target, mtime: now }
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
  const cmp = (a, b) => {
    if (analysisActive.value) {
      const aIssue = namingIssues.value[a.path] ? 1 : 0
      const bIssue = namingIssues.value[b.path] ? 1 : 0
      if (aIssue !== bIssue) return bIssue - aIssue
    }
    if (sortMode.value === 'name-asc') return a.name.localeCompare(b.name)
    if (sortMode.value === 'name-desc') return b.name.localeCompare(a.name)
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
  selectedTmdb.value = null
  tmdbResults.value = []
  showSeasonPanel.value = false
  _autoSearchFn?.()
}
export function toggleAll(val) {
  checked.value = val ? new Set(filtered.value.map((_, i) => i)) : new Set()
  _autoSearchFn?.()
}

// ─── DELETE ───
export async function deleteFile(f) {
  const ok = await mkConfirm({
    title: _t('common.confirmTitle.delete'),
    message: _t('mediaManager.confirmDelete', { name: f.name }),
    variant: 'danger',
    confirmLabel: _t('common.delete'),
  })
  if (!ok) return
  try {
    const res = await apiFetch('/api/media/delete', {
      method: 'POST',
      body: JSON.stringify({ path: f.path }),
    })
    const data = await res.json()
    if (data.error) {
      console.error('[mediaManagerNavigation.deleteFile] backend error', data.error)
      showToast(mediaManagerErrorMessage(data.error), TOAST_TYPE.ERR)
    } else {
      showToast(_t('mediaManager.deleted'), TOAST_TYPE.OK)
      loadFiles()
    }
  } catch (e) {
    console.error('[mediaManagerNavigation.deleteFile] request failed', e)
    showToast(mediaManagerErrorMessage(e?.message), TOAST_TYPE.ERR)
  }
}
export async function deleteSelected() {
  // Read before asking: the list may change while the question is on screen, and
  // the same positions would then name other files.
  const selected = [...checked.value].map(i => filtered.value[i]).filter(Boolean)
  if (!selected.length) return
  if (selected.length === 1) return deleteFile(selected[0])
  const paths = selected.map(f => f.path)
  const ok = await mkConfirm({
    title: _t('common.confirmTitle.delete'),
    message: _t('mediaManager.confirmDeleteBatch', { count: paths.length }),
    variant: 'danger',
    confirmLabel: _t('common.delete'),
  })
  if (!ok) return
  try {
    const res = await apiFetch('/api/media/delete-batch', {
      method: 'POST',
      body: JSON.stringify({ paths }),
    })
    const data = await res.json()
    if (data.errors > 0)
      showToast(
        _t('mediaManager.deletedPartial', { ok: data.deleted, errors: data.errors }),
        TOAST_TYPE.WARN,
      )
    else showToast(_t('mediaManager.deleted'), TOAST_TYPE.OK)
    checked.value = new Set()
    loadFiles()
  } catch {
    showToast(_t('common.networkError'), TOAST_TYPE.ERR)
  }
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
