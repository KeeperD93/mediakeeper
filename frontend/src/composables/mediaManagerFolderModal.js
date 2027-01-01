import { computed } from 'vue'
import {
  apiPost,
  showToast,
  _t,
  CATS,
  activeCat,
  subPath,
  files,
  modalFolders,
  renaming,
  folderTarget,
  folderSeriesName,
  folderAudioTags,
  folderBatchAudioTags,
  folderSeasonTags,
  folderPreview,
  folderExistingDirs,
  selectedTmdb,
  seasons,
  titleLang,
  _ALL_AUDIO_TAGS,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { baseName, sanitize, detectSeasonNum } from './mediaManagerHelpers'
import { loadFiles, followRename } from './mediaManagerNavigation'
import { renameOrAsk } from './mediaManagerMerge'
import { mediaManagerErrorMessage, mediaManagerFailureMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'
import { SEASON_WORDS, TMDB_LANGS } from '@/constants/tmdbLangs'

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
  folderTarget.value = { cat: activeCat.value, sub: subPath.value }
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

// The series the open folder is about, once it was found; at the root of a tab,
// the folders are those of different series.
const _openSeries = () =>
  folderTarget.value.sub && selectedTmdb.value?.type === 'tv' ? selectedTmdb.value.title : null

// Two titles are the same whatever separates their words, the year left out.
const _titleKey = title =>
  title
    .replace(/(?<=\S)[\s._(-]*\b(19|20)\d{2}\b.*$/, '')
    .normalize('NFC')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
    .toLowerCase()
const _SEASON_ON = new RegExp(`^\\d{1,2}$|\\b(?:${SEASON_WORDS}|s)[\\s._-]*\\d{1,2}\\b.*$`, 'i')
const _titleBeforeSeason = name => _titleKey(name.replace(_SEASON_ON, ''))

/** The name of a season folder, in the language titles are looked up in: "Season 01". */
export const seasonFolder = number =>
  `${TMDB_LANGS.find(lang => lang.code === titleLang.value)?.season ?? 'Season'} ${String(number).padStart(2, '0')}`

/**
 * Proposes "Season 01" for the folders of the open series. A season alone would
 * lose the title of any other one: those keep their name.
 */
export function autoDetectFolders() {
  const series = _openSeries()
  const known = ['', series ?? '', folderTarget.value.sub.split('/').pop()].map(_titleKey)
  const isSeason = d => series !== null && detectSeasonNum(d.name) !== null
  const others = new Set(
    folderExistingDirs.value
      .filter(isSeason)
      .map(d => _titleBeforeSeason(d.name))
      .filter(title => !known.includes(title)),
  )
  // One other title for them all is the series in another language.
  const isOurs = d => others.size < 2 || known.includes(_titleBeforeSeason(d.name))
  folderExistingDirs.value = folderExistingDirs.value.map(d => ({
    ...d,
    newName: isSeason(d) && isOurs(d) ? seasonFolder(detectSeasonNum(d.name)) : d.name,
  }))
}

export function detectSeasons() {
  autoDetectFolders()
  if (_openSeries() === null)
    showToast(_t('mediaManager.autoDetectNeedsSeries'), TOAST_TYPE.INFO, 8000)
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

export function updateFolderPreview() {
  const name = sanitize(folderSeriesName.value.trim() || 'Series name')
  const audioArr = [...folderAudioTags.value]
  const suf = audioArr.length ? ` (${audioArr.join(' ')})` : ''
  let p = `📁 ${name}\n`
  const active = folderSeasonTags.value.filter(s => s.active)
  active.forEach(s => {
    p += `  └── 📁 ${seasonFolder(s.season)}${suf}\n`
  })
  if (!active.length) p += `  (${_t('mediaManager.folderRenameOnly')})`
  folderPreview.value = p
}

export function toggleAudioTag(tag) {
  const s = new Set(folderAudioTags.value)
  if (s.has(tag)) s.delete(tag)
  else s.add(tag)
  folderAudioTags.value = s
  updateFolderPreview()
}

// The path of the open folder once renamed, ``null`` when it kept its name: the
// user said no, or was told why.
async function _renameOpenFolder(cat, sub, name) {
  try {
    const data = await renameOrAsk('rename-folder', { cat, subpath: sub, new_name: name })
    if (data?.error) throw new Error(data.error)
    return data?.new_path ?? null
  } catch (e) {
    console.error('[mediaManagerFolderModal.renameOpenFolder] failed', e)
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR, 8000)
    return null
  }
}

async function _createSeasons(parentPath, names) {
  try {
    const { results } = await apiPost('/api/media/create-folders', {
      folders: names.map(name => ({ parent_path: parentPath, folder_name: name })),
    })
    const refused = results.find(r => r.error)
    if (refused) throw new Error(refused.error)
    return true
  } catch (e) {
    console.error('[mediaManagerFolderModal.createSeasons] failed', e)
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR, 8000)
    return false
  }
}

export async function execFolderOrganize() {
  const seriesName = sanitize(folderSeriesName.value.trim())
  if (!seriesName) {
    showToast(_t('mediaManager.seriesNameMissing'), TOAST_TYPE.ERR)
    return
  }
  const audioSuffix = folderAudioTags.value.size ? ` (${[...folderAudioTags.value].join(' ')})` : ''
  const seasons = folderSeasonTags.value
    .filter(s => s.active)
    .map(s => `${seasonFolder(s.season)}${audioSuffix}`)
  modalFolders.value.show = false
  setProgress(15)
  const { cat, sub } = folderTarget.value
  const root = (CATS.value.find(c => c.key === cat)?.path ?? '').replace(/\/$/, '')
  const toRename = sub && sub.split('/').pop() !== seriesName
  const seriesPath = toRename
    ? await _renameOpenFolder(cat, sub, seriesName)
    : `${root}/${sub || seriesName}`
  if (seriesPath) {
    if (toRename) followRename(cat, sub, seriesPath)
    setProgress(55)
    if (!seasons.length || (await _createSeasons(seriesPath, seasons)))
      showToast(_organized(toRename, seasons.length), TOAST_TYPE.OK)
  }
  endProgress()
  // Whatever happened: a merge may have moved part of the folder before stopping.
  loadFiles()
}

function _organized(renamed, count) {
  if (renamed && count) return _t('mediaManager.folderRenamedWithSeasons', { count })
  if (renamed) return _t('mediaManager.folderRenamedSimple')
  return count ? _t('mediaManager.seasonsCreated', { count }) : _t('mediaManager.done')
}

export async function execRenameAllFolders() {
  if (renaming.value) return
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
  renaming.value = true
  setProgress(5)
  // Old path → new one, of the folders that did take their new name.
  const renamed = new Map()
  const reasons = new Set()
  let declined = 0
  for (let i = 0; i < toRename.length; i++) {
    const { path, newName } = toRename[i]
    setProgress(5 + 90 * ((i + 1) / toRename.length))
    try {
      const data = await renameOrAsk('rename', { old_path: path, new_name: newName })
      if (!data) declined++
      else if (data.error) reasons.add(mediaManagerErrorMessage(data.error))
      else renamed.set(path, data.new_path)
    } catch (e) {
      console.error('[mediaManagerFolderModal.execRenameAllFolders] request failed', e)
      reasons.add(mediaManagerFailureMessage(e))
    }
  }
  endProgress()
  renaming.value = false
  const err = toRename.length - renamed.size - declined
  reasons.forEach(reason => reason && showToast(reason, TOAST_TYPE.ERR, 8000))
  let msg = _t('mediaManager.foldersRenamed', { count: renamed.size })
  if (err > 0) msg += ' · ' + _t('mediaManager.errorsCount', { count: err })
  if (renamed.size || err) showToast(msg, err === 0 ? TOAST_TYPE.OK : TOAST_TYPE.ERR)
  // A folder that kept its name keeps its path: the next try must still mean that one.
  folderExistingDirs.value = folderExistingDirs.value.map(d => {
    const path = renamed.get(d.path)
    if (!path) return d
    const name = baseName(path)
    return { name, path, newName: name }
  })
  loadFiles()
}
