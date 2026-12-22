import { computed } from 'vue'
import {
  apiFetch,
  showToast,
  _t,
  CATS,
  activeCat,
  subPath,
  files,
  modalFolders,
  folderSeriesName,
  folderAudioTags,
  folderBatchAudioTags,
  folderSeasonTags,
  folderPreview,
  folderExistingDirs,
  selectedTmdb,
  seasons,
  _ALL_AUDIO_TAGS,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { sanitize, detectSeasonNum } from './mediaManagerHelpers'
import { loadFiles, shownPlace } from './mediaManagerNavigation'
import { mediaManagerErrorMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'

export const canFolders = computed(() => !!selectedTmdb.value || !!subPath.value)

function _stripAudioSuffix(name) {
  const re = new RegExp(
    `\\s*\\((?:${_ALL_AUDIO_TAGS.join('|')})(?:\\s+(?:${_ALL_AUDIO_TAGS.join('|')}))*\\)\\s*$`,
    'i',
  )
  return name.replace(re, '').trim()
}

function _applyBatchAudioTagsToAll() {
  const tags = [...folderBatchAudioTags.value]
  const suffix = tags.length ? ` (${tags.join(' ')})` : ''
  folderExistingDirs.value = folderExistingDirs.value.map(d => {
    const base = _stripAudioSuffix(d.newName || d.name)
    return { ...d, newName: base + suffix }
  })
}

export function openFolderModal() {
  const item = selectedTmdb.value
  if (item) {
    folderSeriesName.value = item.year ? `${item.title} (${item.year})` : item.title || ''
    folderSeasonTags.value = seasons.value.map(s => ({ season: s.number, active: true }))
  } else if (subPath.value) {
    folderSeriesName.value = subPath.value.split('/').pop()
    folderSeasonTags.value = []
  } else return
  folderAudioTags.value = new Set()
  folderBatchAudioTags.value = new Set()
  folderExistingDirs.value = files.value
    .filter(f => f.type === FILE_TYPE.FOLDER)
    .map(({ name, path }) => ({ name, path }))
  autoDetectFolders()
  updateFolderPreview()
  modalFolders.value.show = true
}

export function toggleBatchAudioTag(tag) {
  const s = new Set(folderBatchAudioTags.value)
  if (s.has(tag)) s.delete(tag)
  else s.add(tag)
  folderBatchAudioTags.value = s
  _applyBatchAudioTagsToAll()
}

export function autoDetectFolders() {
  folderExistingDirs.value = folderExistingDirs.value.map(d => {
    // At the root of a tab, the folders are those of different series: a season
    // alone would lose the series, and give two of them the same name.
    const sNum = subPath.value ? detectSeasonNum(d.name) : null
    return { ...d, newName: sNum !== null ? `Saison ${String(sNum).padStart(2, '0')}` : d.name }
  })
}

// Compared as the server writes a name; a network share may not tell capitals apart.
const _nameKey = name => sanitize(name).normalize('NFC').toLowerCase()

/**
 * Paths of the folders about to take the name of another one, the name it has
 * now included: they are renamed in turn, and the server merges two folders of
 * the same name.
 */
export const folderNameClashes = computed(() => {
  const holders = new Map()
  const renamed = []
  for (const { name, newName, path } of folderExistingDirs.value) {
    const parent = path.slice(0, path.lastIndexOf('/') + 1)
    const next = parent + _nameKey(newName || name)
    for (const key of new Set([parent + _nameKey(name), next]))
      holders.set(key, (holders.get(key) ?? 0) + 1)
    if (newName && newName !== name) renamed.push({ path, next })
  }
  return new Set(renamed.filter(r => holders.get(r.next) > 1).map(r => r.path))
})

export function toastFolderMerged(name) {
  showToast(_t('mediaManager.folderMerged', { name }), TOAST_TYPE.WARN, 8000)
}

export function updateFolderPreview() {
  const name = sanitize(folderSeriesName.value.trim() || 'Series name')
  const audioArr = [...folderAudioTags.value]
  const suf = audioArr.length ? ` (${audioArr.join(' ')})` : ''
  let p = `📁 ${name}\n`
  const active = folderSeasonTags.value.filter(s => s.active)
  active.forEach(s => {
    p += `  └── 📁 Saison ${String(s.season).padStart(2, '0')}${suf}\n`
  })
  if (!active.length) p += '  (renommage du dossier uniquement)'
  folderPreview.value = p
}

export function toggleAudioTag(tag) {
  const s = new Set(folderAudioTags.value)
  if (s.has(tag)) s.delete(tag)
  else s.add(tag)
  folderAudioTags.value = s
  updateFolderPreview()
}

export async function execFolderOrganize() {
  const seriesName = sanitize(folderSeriesName.value.trim())
  if (!seriesName) {
    showToast(_t('mediaManager.seriesNameMissing'), TOAST_TYPE.ERR)
    return
  }
  const audioSuffix = folderAudioTags.value.size ? ` (${[...folderAudioTags.value].join(' ')})` : ''
  const active = folderSeasonTags.value.filter(s => s.active)
  modalFolders.value.show = false
  setProgress(15)
  // Read once: the user may open another place before the server has answered.
  const place = shownPlace.value
  const sub = subPath.value
  const root = (CATS.value.find(c => c.key === activeCat.value)?.path ?? '').replace(/\/$/, '')
  const toRename = sub && sub.split('/').pop() !== seriesName
  let seriesPath = `${root}/${sub || seriesName}`
  if (toRename) {
    try {
      const rfRes = await apiFetch('/api/media/rename-folder', {
        method: 'POST',
        body: JSON.stringify({ cat: activeCat.value, subpath: sub, new_name: seriesName }),
      })
      const rfData = await rfRes.json()
      if (rfData.error) {
        console.error('[mediaManagerFolderModal] backend rename-folder error', rfData.error)
        showToast(mediaManagerErrorMessage(rfData.error), TOAST_TYPE.ERR)
        endProgress()
        // A merge may have moved part of the folder before stopping.
        loadFiles()
        return
      }
      seriesPath = rfData.new_path
      if (rfData.merged) toastFolderMerged(seriesName)
    } catch (e) {
      console.error('[mediaManagerFolderModal] failed to rename folder', e)
      showToast(_t('common.networkError'), TOAST_TYPE.ERR)
      endProgress()
      return
    }
  }
  setProgress(55)
  if (active.length > 0) {
    await apiFetch('/api/media/create-folders', {
      method: 'POST',
      body: JSON.stringify({
        folders: active.map(s => ({
          parent_path: seriesPath,
          folder_name: `Saison ${String(s.season).padStart(2, '0')}${audioSuffix}`,
        })),
      }),
    })
  }
  endProgress()
  const msg =
    sub && active.length
      ? _t('mediaManager.folderRenamedWithSeasons', { count: active.length })
      : sub
        ? _t('mediaManager.folderRenamedSimple')
        : active.length
          ? _t('mediaManager.seasonsCreated', { count: active.length })
          : _t('mediaManager.done')
  showToast(msg, TOAST_TYPE.OK)
  if (toRename && shownPlace.value === place)
    subPath.value = [...sub.split('/').slice(0, -1), seriesName].join('/')
  loadFiles()
}

export async function execRenameAllFolders() {
  // Copied: the window stays open, and a name edited meanwhile was not checked.
  const toRename = folderExistingDirs.value
    .filter(d => d.newName && d.newName !== d.name)
    .map(({ path, newName }) => ({ path, newName }))
  if (!toRename.length) {
    showToast(_t('mediaManager.noFoldersToRename'), TOAST_TYPE.ERR)
    return
  }
  if (folderNameClashes.value.size) {
    showToast(_t('mediaManager.folderNamesClash'), TOAST_TYPE.ERR)
    return
  }
  setProgress(5)
  // Old path → new one, of the folders that did take their new name.
  const renamed = new Map()
  const reasons = new Set()
  for (let i = 0; i < toRename.length; i++) {
    const { path, newName } = toRename[i]
    setProgress(5 + 90 * ((i + 1) / toRename.length))
    try {
      const res = await apiFetch('/api/media/rename', {
        method: 'POST',
        body: JSON.stringify({ old_path: path, new_name: newName }),
      })
      const data = await res.json()
      if (data.error) reasons.add(mediaManagerErrorMessage(data.error))
      else renamed.set(path, data.new_path)
      if (data.merged) toastFolderMerged(newName)
    } catch (e) {
      console.error('[mediaManagerFolderModal.execRenameAllFolders] request failed', e)
      reasons.add(mediaManagerErrorMessage(e?.message))
    }
  }
  endProgress()
  const err = toRename.length - renamed.size
  reasons.forEach(reason => reason && showToast(reason, TOAST_TYPE.ERR, 8000))
  let msg = _t('mediaManager.foldersRenamed', { count: renamed.size })
  if (err > 0) msg += ' · ' + _t('mediaManager.errorsCount', { count: err })
  showToast(msg, err === 0 ? TOAST_TYPE.OK : TOAST_TYPE.ERR)
  // A folder that kept its name keeps its path: the next try must still mean that one.
  folderExistingDirs.value = folderExistingDirs.value.map(d => {
    const path = renamed.get(d.path)
    if (!path) return d
    const name = path.slice(path.lastIndexOf('/') + 1)
    return { name, path, newName: name }
  })
  loadFiles()
}
