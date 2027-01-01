import { watch } from 'vue'
import {
  apiGet,
  apiFetch,
  showToast,
  _t,
  activeCat,
  multiCatMode,
  filtered,
  checked,
  dragSources,
  dragOverCat,
  moveConflicts,
  showMoveConflictModal,
  pendingMoveFiles,
  pendingMoveDest,
  moveHistory,
  _saveMoveHistory,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { loadFiles } from './mediaManagerNavigation'
import {
  isAnswerLost,
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from './mediaManagerErrors'
import { QUEUED_PROMPT_GUARD_MS } from '@/composables/useConfirm'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'

export function fileDragStart(idx) {
  const grouped = checked.value.has(idx) && checked.value.size > 1
  dragSources.value = (grouped ? [...checked.value] : [idx]).map(i => filtered.value[i])
  // The browser says nothing of a drag whose row was drawn again meanwhile: the
  // next press tells that it is over, and nothing is held any more.
  document.addEventListener('mousedown', fileDragEnd, { once: true, capture: true })
}
export function fileDragEnd() {
  dragSources.value = []
  dragOverCat.value = null
}

export async function dropOnCat(destCat) {
  const filesToMove = dragSources.value
  fileDragEnd()
  if (!filesToMove.length || (destCat === activeCat.value && !multiCatMode.value)) return
  try {
    const rootData = await apiGet(`/api/media/rootpath/${destCat}`)
    if (rootData?.error) {
      console.error('[mediaManagerMove.dropOnCategory] backend error', rootData.error)
      showToast(mediaManagerErrorMessage(rootData.error), TOAST_TYPE.ERR)
      return
    }
    await _checkAndMove(filesToMove, rootData.path)
  } catch {
    showToast(_t('common.networkError'), TOAST_TYPE.ERR)
  }
}

export async function dropOnFolder(dest) {
  const filesToMove = dragSources.value.filter(f => f.path !== dest.path)
  fileDragEnd()
  if (dest.type !== FILE_TYPE.FOLDER || !filesToMove.length) return
  await _checkAndMove(filesToMove, dest.path)
}

// ─── CONFLICT CHECK BEFORE MOVE ───
async function _conflictsOf(filesToMove, destPath) {
  const res = await apiFetch('/api/media/check-move-conflicts', {
    method: 'POST',
    body: JSON.stringify({ file_names: filesToMove.map(f => f.name), dest_folder: destPath }),
  })
  return (await res.json()).conflicts ?? []
}

async function _conflictWindowClosed() {
  await new Promise(resolve => {
    watch(showMoveConflictModal, resolve, { once: true })
  })
  // The second click of a double click is no answer to the next window.
  await new Promise(resolve => {
    setTimeout(resolve, QUEUED_PROMPT_GUARD_MS)
  })
}

export async function _checkAndMove(filesToMove, destPath) {
  try {
    let conflicts = await _conflictsOf(filesToMove, destPath)
    // The window asks about one move: put in its place, the names of another one
    // would be replaced by an answer given to the first. Read again afterwards,
    // that first move having changed the folder.
    while (conflicts.length && showMoveConflictModal.value) {
      await _conflictWindowClosed()
      conflicts = await _conflictsOf(filesToMove, destPath)
    }
    if (conflicts.length) {
      moveConflicts.value = conflicts
      pendingMoveFiles.value = filesToMove
      pendingMoveDest.value = destPath
      showMoveConflictModal.value = true
      return
    }
  } catch {
    /* silent: the server never replaces a file the user did not agree to */
  }
  await _execMoveFiles(filesToMove, destPath)
}

export async function execMoveWithOverwrite(overwrite) {
  showMoveConflictModal.value = false
  const filesToMove = [...pendingMoveFiles.value]
  const dest = pendingMoveDest.value
  pendingMoveFiles.value = []
  pendingMoveDest.value = ''
  const conflictNames = new Set(moveConflicts.value.map(c => c.name))
  if (!overwrite) {
    const safeFiles = filesToMove.filter(f => !conflictNames.has(f.name))
    moveConflicts.value = []
    if (!safeFiles.length) {
      showToast(_t('mediaManager.moveCancelled'), TOAST_TYPE.WARN)
      return
    }
    await _execMoveFiles(safeFiles, dest)
  } else {
    moveConflicts.value = []
    await _execMoveFiles(filesToMove, dest, conflictNames)
  }
}

export function cancelMoveConflict() {
  showMoveConflictModal.value = false
  moveConflicts.value = []
  pendingMoveFiles.value = []
  pendingMoveDest.value = ''
}

// ``replacing`` holds the names the user agreed to replace.
export async function _execMoveFiles(filesToMove, dest, replacing = new Set()) {
  setProgress(5)
  const overwrite = replacing.size > 0
  const pending = new Set(replacing)
  const results = await Promise.allSettled(
    filesToMove.map(f =>
      // Each of them once: ``delete`` answers true the first time only, so a
      // second file of the same name cannot replace the one just moved.
      apiFetch(pending.delete(f.name) ? '/api/media/move-overwrite' : '/api/media/move', {
        method: 'POST',
        body: JSON.stringify({ src_path: f.path, dest_folder: dest }),
      }).then(r => r.json()),
    ),
  )
  setProgress(95)
  let ok = 0
  let failed = 0
  const errors = new Set()
  results.forEach((r, i) => {
    if (r.status === 'fulfilled' && !r.value?.error) {
      ok++
      return
    }
    failed++
    console.error('[mediaManagerMove.execMoveFiles] move failed', r.value?.error ?? r.reason)
    const reason = r.value
      ? mediaManagerErrorMessage(r.value.error)
      : mediaManagerFailureMessage(r.reason)
    // A rate limit's own toast already says it: its reason resolves to nothing. Without an
    // answer, one sentence for them all.
    if (reason)
      errors.add(isAnswerLost(r.reason) ? reason : `${filesToMove[i]?.name || '?'} : ${reason}`)
  })
  if (ok > 0) _recordMoveHistory(filesToMove, dest, results)
  endProgress()
  if (failed === 0) {
    showToast(
      _t('mediaManager.filesMoved', { count: ok }) +
        (overwrite ? ' ' + _t('mediaManager.overwritten') : ''),
      TOAST_TYPE.OK,
    )
  } else {
    errors.forEach(msg => showToast(msg, TOAST_TYPE.ERR, 8000))
    if (ok > 0) showToast(_t('mediaManager.partialResult', { ok, errors: failed }), TOAST_TYPE.WARN)
  }
  checked.value = new Set()
  loadFiles()
}

/**
 * A move as the history keeps it. ``state`` is the size and date the server read
 * once the file was there: they tell it, when the move is undone, from one that
 * took its place since. A folder has none.
 */
export function moveRecord(f, dest, state) {
  return { name: f.name, oldPath: f.path, newPath: `${dest}/${f.name}`, state }
}

function _recordMoveHistory(files, dest, results) {
  const items = files.flatMap((f, i) => {
    const { status, value } = results[i]
    return status === 'fulfilled' && !value?.error ? [moveRecord(f, dest, value?.state)] : []
  })
  if (!items.length) return
  moveHistory.value.unshift({ timestamp: Date.now(), items, dest })
  _saveMoveHistory()
}
