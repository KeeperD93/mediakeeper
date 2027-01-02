import * as mmState from './mediaManagerState'
import {
  apiGet,
  apiFetch,
  showToast,
  _t,
  activeCat,
  subPath,
  files,
  filtered,
  hiddenCount,
  checked,
  selectedTmdb,
  tmdbResults,
  currentSeason,
  searchType,
  newNames,
  naming,
  titleLang,
  expandedFolders,
  expandedMode,
  moveHistory,
  _saveMoveHistory,
  dragSources,
  extractionRunning,
  setExtractionCancelled,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { getGenreCategory } from './mediaManagerHelpers'
import { episodeOf, readBareNumbers, seasonOfFolder } from './mediaManagerEpisodes'
import { loadFiles, saveTags, checkedFiles, checkedDirs } from './mediaManagerNavigation'
import { listInside } from './mediaManagerListing'
import { fileDragEnd, moveRecord } from './mediaManagerMove'
import { writeNames } from './mediaManagerNaming'
import { takeTurn } from './mediaManagerTurns'
import { pickTMDB } from './mediaManagerTmdb'
import { mediaManagerErrorMessage, mediaManagerFailureMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'
import { TMDB_LANGS } from '@/constants/tmdbLangs'

// ─── FILES OF THE CHOSEN FOLDERS ───
// The place is read once, at the start: the user may open another tab meanwhile.
function _placesOf(dirs) {
  const inFolder = subPath.value ? `${subPath.value}/` : ''
  // From "All", each folder is that of its own tab.
  return dirs.map(d => [d._cat ?? activeCat.value, inFolder + d.name])
}

const _foldersUnreadable = n => _t('mediaManager.foldersUnreadable', { count: n }, n)

// "No file" is only said of folders that were read and hold nothing.
function _whyNoFile({ hidden, unreadable }, emptyKey) {
  if (unreadable) return _foldersUnreadable(unreadable)
  if (hidden) return _t('mediaManager.onlyHiddenInFolders', { count: hidden }, hidden)
  return _t(emptyKey)
}

async function _expandFolders(dirs, wanted) {
  const folders = _placesOf(dirs)
  const found = await listInside(folders)
  const allFiles = found.files
  if (!wanted()) return null
  if (!allFiles.length) {
    showToast(_whyNoFile(found, 'mediaManager.noFilesInSelectedFolders'), TOAST_TYPE.ERR)
    return null
  }
  if (found.unreadable) showToast(_foldersUnreadable(found.unreadable), TOAST_TYPE.WARN, 8000)
  expandedFolders.value = folders
  files.value = allFiles
  hiddenCount.value = found.hidden
  filtered.value = allFiles
  checked.value = new Set(allFiles.map((_, i) => i))
  return allFiles
}

// ─── EXTRACTION FICHIERS DE SOUS-DOSSIERS ───
export function cancelExtraction() {
  setExtractionCancelled(true)
}

export async function extractFromSubfolders() {
  if (extractionRunning.value) return
  const dirs = checkedDirs.value
  if (!dirs.length) {
    showToast(_t('mediaManager.selectFoldersToExtract'), TOAST_TYPE.ERR)
    return
  }
  // The folder on screen now, where the files go up to, whatever is opened meanwhile.
  const destPath = dirs[0].path.slice(0, dirs[0].path.lastIndexOf('/'))
  extractionRunning.value = true
  setExtractionCancelled(false)
  setProgress(5)
  const found = await listInside(_placesOf(dirs), () => mmState.extractionCancelled)
  const filesToMove = found.files
  if (mmState.extractionCancelled) {
    endProgress()
    extractionRunning.value = false
    showToast(_t('mediaManager.extractionCancelled'), TOAST_TYPE.WARN)
    checked.value = new Set()
    loadFiles()
    return
  }
  if (!filesToMove.length) {
    endProgress()
    extractionRunning.value = false
    showToast(_whyNoFile(found, 'mediaManager.noFilesInSubfolders'), TOAST_TYPE.ERR)
    return
  }
  let ok = 0,
    errCount = 0
  const reasons = new Set()
  const movedItems = []
  for (let i = 0; i < filesToMove.length; i++) {
    if (mmState.extractionCancelled) break
    setProgress(5 + 90 * ((i + 1) / filesToMove.length))
    try {
      const res = await apiFetch('/api/media/move', {
        method: 'POST',
        body: JSON.stringify({ src_path: filesToMove[i].path, dest_folder: destPath }),
      })
      const data = await res.json()
      if (data.error) {
        errCount++
        reasons.add(mediaManagerErrorMessage(data.error))
      } else {
        ok++
        movedItems.push(moveRecord(filesToMove[i], destPath, data.state))
      }
    } catch (e) {
      errCount++
      reasons.add(mediaManagerFailureMessage(e))
    }
  }
  if (movedItems.length) {
    moveHistory.value.unshift({ timestamp: Date.now(), items: movedItems, dest: destPath })
    _saveMoveHistory()
  }
  endProgress()
  extractionRunning.value = false
  // Said once each, however many files share it; a rate limit's own toast is enough.
  reasons.forEach(reason => reason && showToast(reason, TOAST_TYPE.ERR, 8000))
  if (mmState.extractionCancelled)
    showToast(_t('mediaManager.extractionCancelledPartial', { count: ok }), TOAST_TYPE.WARN)
  else if (errCount === 0)
    showToast(_t('mediaManager.filesExtracted', { count: ok }), TOAST_TYPE.OK)
  else
    showToast(
      _t('mediaManager.partialResult', { ok, errors: errCount }),
      errCount > 0 && ok === 0 ? TOAST_TYPE.ERR : TOAST_TYPE.WARN,
    )
  if (found.unreadable) showToast(_foldersUnreadable(found.unreadable), TOAST_TYPE.WARN, 8000)
  if (found.hidden)
    showToast(
      _t('mediaManager.leftInFolders', { count: found.hidden }, found.hidden),
      TOAST_TYPE.WARN,
      8000,
    )
  checked.value = new Set()
  loadFiles()
}

// ─── NAME GENERATION ───
// Another place, "Clear" or another request ends the one under way.
async function _whileNaming(forFiles, generate) {
  const wanted = takeTurn('names')
  naming.value = { forFiles }
  try {
    await generate(wanted)
  } finally {
    if (wanted()) naming.value = null
  }
}

export async function doMatch(addMode = false) {
  if (!selectedTmdb.value) return
  const chosen = [...checkedDirs.value, ...checkedFiles.value]
  await _whileNaming(!addMode, wanted => _generate(wanted, chosen, addMode))
}

async function _generate(wanted, chosen, addMode = false) {
  const item = selectedTmdb.value
  const fr = item.title || ''
  const year = item.year || ''
  if (addMode) {
    await _doMatchFromTMDB(item, fr, year, wanted)
  } else {
    let matchFiles
    const dirs = chosen.filter(f => f.type === FILE_TYPE.FOLDER)
    if (dirs.length) {
      matchFiles = await _expandFolders(dirs, wanted)
      if (!matchFiles) return
    } else if (chosen.length) {
      matchFiles = chosen
    } else {
      filtered.value.forEach((f, i) => {
        if (f.type === FILE_TYPE.FILE) checked.value.add(i)
      })
      matchFiles = [...checked.value]
        .sort((a, b) => a - b)
        .map(i => filtered.value[i])
        .filter(f => f?.type === FILE_TYPE.FILE)
    }
    if (!matchFiles?.length) {
      showToast(_t('mediaManager.noVideoFilesFound'), TOAST_TYPE.ERR)
      return
    }
    newNames.value = []
    await _doMatchFromFiles(item, fr, year, matchFiles, wanted)
    if (!wanted()) return
    const tagsToSave = {}
    newNames.value.forEach(n => {
      if (n.category) {
        tagsToSave[n.name] = n.category
        if (n.oldName) tagsToSave[n.oldName] = n.category
      }
    })
    if (Object.keys(tagsToSave).length) saveTags(tagsToSave)
  }
  if (checked.value.size > 0 && !expandedMode.value) {
    const ckd = filtered.value.filter((f, i) => checked.value.has(i))
    const unkcd = filtered.value.filter((f, i) => !checked.value.has(i))
    filtered.value = [...ckd, ...unkcd]
    checked.value = new Set(ckd.map((f, i) => i))
  }
  const seenPaths = new Set()
  const seenEpKeys = new Set()
  newNames.value = newNames.value.filter(n => {
    if (n.path) {
      if (seenPaths.has(n.path)) return false
      seenPaths.add(n.path)
      return true
    }
    const key = n.name.toLowerCase()
    if (seenEpKeys.has(key)) return false
    seenEpKeys.add(key)
    return true
  })
}

async function _doMatchFromTMDB(item, fr, year, wanted) {
  const lang = titleLang.value
  const langParam = `?language=${encodeURIComponent(lang)}`
  const seasonsToLoad = []
  if (!currentSeason.value) {
    const s = await apiGet(`/api/media/tmdb/tv/${item.id}/seasons${langParam}`)
    seasonsToLoad.push(...(Array.isArray(s) ? s.map(x => x.number) : []))
  } else seasonsToLoad.push(currentSeason.value)
  for (const sNum of seasonsToLoad) {
    const eps = await apiGet(`/api/media/tmdb/tv/${item.id}/season/${sNum}${langParam}`)
    if (!wanted()) return
    if (!Array.isArray(eps) || !eps.length) continue
    const names = await writeNames(
      eps.map(ep => _episode(fr, year, sNum, ep.number, ep, 'episode.mkv')),
    )
    if (!wanted()) return
    names.forEach((name, i) => {
      if (name && !newNames.value.find(n => n.name === name))
        newNames.value.push({
          name,
          ext: 'mkv',
          path: '',
          oldName: '',
          mismatch: false,
          numbers: { season: sNum, episode: eps[i].number },
        })
    })
    _sayEmptyNames(names)
  }
}

/** An episode as the server names it; ``current``: the present name of its file. */
function _episode(title, year, season, episode, known, current) {
  const { name = '', date = '' } = known
  return { is_series: true, title, year: +year || null, season, episode, name, date, current }
}

function _sayEmptyNames(names) {
  if (names.includes(null)) showToast(_t('fileManager.whyLong.nothing_left'), TOAST_TYPE.WARN)
}

async function _doMatchFromFiles(item, fr, year, matchFiles, wanted) {
  if (searchType.value === 'movie') {
    for (const f of matchFiles) {
      const ext = f.name.includes('.') ? f.name.split('.').pop() : ''
      let title = fr,
        original = item.original || '',
        movieYear = year,
        genreIds = item.genre_ids || []
      if (matchFiles.length > 1) {
        const guessTitle = f.name
          .replace(/\.[^.]+$/, '')
          .replace(/\b(19|20)\d{2}\b.*/, '')
          .replace(/[._]/g, ' ')
          .replace(/\b(seasons?|seasons?|episodes?|episodes?|ep\s*\d+)\b.*/i, '')
          .replace(
            /\b(FRENCH|MULTi|VOSTFR|BluRay|WEBRip|HDTV|x264|x265|H264|H265|1080p|720p|4K|HDR|PROPER|REPACK|EXTENDED|Complete|Integrale|Complete|Coffret|Collection|Pack)\b.*/i,
            '',
          )
          .trim()
        try {
          const lang = titleLang.value
          const results = await apiGet(
            `/api/media/tmdb/search/movie?q=${encodeURIComponent(guessTitle)}&language=${encodeURIComponent(lang)}`,
          )
          if (results?.length) {
            title = results[0].title
            original = results[0].original || ''
            movieYear = results[0].year || ''
            genreIds = results[0].genre_ids || []
          } else title = guessTitle
        } catch {
          title = guessTitle
        }
      }
      const names = await writeNames([
        {
          is_series: false,
          title: title || f.name,
          original,
          year: +movieYear || null,
          current: f.name,
        },
      ])
      if (!wanted()) return
      if (names[0])
        newNames.value.push({
          name: names[0],
          ext,
          path: f.path,
          oldName: f.name,
          category: getGenreCategory(genreIds),
        })
      _sayEmptyNames(names)
    }
    return
  }
  const told = matchFiles.map(f => episodeOf(f.name))
  const firstTold = told
    .map(one => one.season)
    .filter(Boolean)
    .sort((a, b) => a - b)[0]
  const usualSeason = currentSeason.value || firstTold || 1
  // Files of several seasons at once: the one chosen in the panel cannot be that of them all.
  const folders = matchFiles.map(f => seasonOfFolder(f.path))
  const byFolder = !currentSeason.value || new Set(folders.filter(n => n !== null)).size > 1
  told.forEach((one, i) => (one.season ??= (byFolder ? folders[i] : null) ?? usualSeason))
  const _lang = titleLang.value
  const episodeWord = TMDB_LANGS.find(one => one.code === _lang)?.episode ?? 'Episode'
  const allEps = {}
  for (const sNum of new Set(told.map(one => one.season))) {
    try {
      const data = await apiGet(
        `/api/media/tmdb/tv/${item.id}/season/${sNum}?language=${encodeURIComponent(_lang)}`,
      )
      allEps[sNum] = Array.isArray(data) ? data : []
    } catch {
      allEps[sNum] = []
    }
  }
  if (!wanted()) return
  const episodeIn = (season, number) => allEps[season].find(e => e.number === number)
  const alone = readBareNumbers(
    told,
    matchFiles.map(f => f.name),
    episodeIn,
  )
  const found = told.map(one => episodeIn(one.season, one.episode))
  // The others are guessed, in the order of the list, among the episodes no file announced. Once
  // some were told by their numbers, one that says its own keeps it: TMDB may have none of that
  // number, as for the second half of a double episode.
  const isNumbered = new Set(told.filter((_, i) => found[i]).map(one => one.season))
  const left = {}
  for (const sNum in allEps) left[sNum] = allEps[sNum].filter(e => !found.includes(e))
  const given = told.map(({ season, episode }, i) => {
    const keepsNumber = episode !== null && isNumbered.has(season)
    return found[i] ?? (keepsNumber ? null : left[season].shift())
  })
  const names = await writeNames(
    matchFiles.map((f, i) => {
      const number = given[i]?.number ?? told[i].episode ?? i + 1
      const known = given[i] ?? { name: `${episodeWord} ${number}` }
      return _episode(fr, year, told[i].season, number, known, f.name)
    }),
  )
  if (!wanted()) return
  matchFiles.forEach((f, i) => {
    if (!names[i]) return
    const { season, episode } = told[i]
    newNames.value.push({
      name: names[i],
      ext: f.name.includes('.') ? f.name.split('.').pop() : '',
      path: f.path,
      oldName: f.name,
      mismatch: !found[i] || alone.has(i),
      // Said only of a season TMDB told of: it may have given no answer.
      isUnknown: !given[i] && episode !== null && allEps[season].length > 0,
    })
  })
  _sayEmptyNames(names)
}

// The files let go on a result are the ones to name, whatever was ticked before
// or is by the time the seasons are known.
export async function dropOnTmdb(tmdbIdx) {
  const item = tmdbResults.value[tmdbIdx]
  const dropped = new Set(dragSources.value.map(f => f.path))
  fileDragEnd()
  const rows = filtered.value.flatMap((f, i) => (dropped.has(f.path) ? [i] : []))
  if (!item || !rows.length) return
  checked.value = new Set(rows)
  const chosen = rows.map(i => filtered.value[i])
  await _whileNaming(true, async wanted => {
    await pickTMDB(tmdbIdx)
    if (wanted() && selectedTmdb.value?.id === item.id) await _generate(wanted, chosen)
  })
}
