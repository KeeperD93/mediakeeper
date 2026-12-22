import {
  apiFetch,
  showToast,
  _t,
  activeCat,
  filtered,
  checked,
  newNames,
  dragSrc,
  dragSources,
  modalConfirm,
  expandedMode,
  renameHistory,
  _saveRenameHistory,
  fileRenameStatus,
  renameErrors,
  showRenameErrorsModal,
  selectedTmdb,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { loadFiles, applyRenameInPlace } from './mediaManagerNavigation'
import { baseName } from './mediaManagerHelpers'
import { mediaManagerErrorMessage } from './mediaManagerErrors'
import { takeTurn } from './mediaManagerTurns'
import { FILE_TYPE } from '@/constants/mediaManager'
import { TOAST_TYPE } from '@/constants/toast'
import { useConfirm } from '@/composables/useConfirm'

const mkConfirm = useConfirm()

// The name given to that file, whose own extension it keeps.
function _givenTo(n, { path, name }) {
  const ext = name.includes('.') ? name.split('.').pop() : ''
  if (!n.ext || !ext || n.ext === ext) return { ...n, path, oldName: name }
  return { ...n, path, oldName: name, name: `${n.name.slice(0, -n.ext.length)}${ext}`, ext }
}

// Each name with its file. One made without a file ("Add season") takes
// the next one free, among the ticked ones or else down the list, as the two
// columns show them side by side.
function _pairNames() {
  const taken = new Set(newNames.value.map(n => n.path))
  const ticked = [...checked.value].sort((a, b) => a - b).map(i => filtered.value[i])
  const free = (ticked.length ? ticked : filtered.value).filter(
    f => f?.type === FILE_TYPE.FILE && !taken.has(f.path),
  )
  const listed = new Map(filtered.value.map(f => [f.path, f]))
  return newNames.value
    .map(n => (n.path || !free.length ? { ...n } : _givenTo(n, free.shift())))
    .filter(n => n.path)
    .map(n => ({ ...n, state: _stateOf(listed.get(n.path)) }))
}

// What tells a file from another one of the same name, if the rename is undone.
const _stateOf = f => f && { size: f.size, mtime: f.mtime }

// ─── RENOMMAGE BATCH ───
// The window shows a copy, and that copy is what is sent: names may still be
// generated behind it, and saying no must leave them as they were.
export function startRename() {
  const lines = _pairNames()
  if (!lines.length) {
    showToast(_t('mediaManager.noFilesToRename'), TOAST_TYPE.ERR)
    return
  }
  modalConfirm.value = { show: true, lines }
}
export function clearRenameErrors() {
  renameErrors.value = []
  showRenameErrorsModal.value = false
}

export async function execRename() {
  modalConfirm.value.show = false
  const toRename = modalConfirm.value.lines
  const statusMap = {}
  toRename.forEach(n => {
    statusMap[n.path] = 'pending'
  })
  fileRenameStatus.value = { ...statusMap }
  setProgress(5)
  let ok = 0,
    errCount = 0
  const historyItems = []
  const errors = []
  for (let i = 0; i < toRename.length; i++) {
    const n = toRename[i]
    fileRenameStatus.value = { ...fileRenameStatus.value, [n.path]: 'renaming' }
    setProgress(5 + 90 * ((i + 1) / toRename.length))
    try {
      const res = await apiFetch('/api/media/rename-batch', {
        method: 'POST',
        body: JSON.stringify({
          items: [{ old_path: n.path, new_name: n.name }],
          cat: activeCat.value,
        }),
      })
      const results = await res.json()
      if (results[0]?.success) {
        fileRenameStatus.value = { ...fileRenameStatus.value, [n.path]: 'done' }
        historyItems.push({
          oldName: n.oldName,
          newName: baseName(results[0].new_path),
          path: n.path,
          newPath: results[0].new_path,
          state: n.state,
        })
        applyRenameInPlace(n.path, results[0].new_path)
        ok++
      } else {
        console.error('[mediaManagerRename.execRename] backend error', results[0]?.error)
        fileRenameStatus.value = { ...fileRenameStatus.value, [n.path]: 'error' }
        errors.push({
          oldName: n.oldName,
          newName: n.name,
          path: n.path,
          reason: mediaManagerErrorMessage(results[0]?.error),
        })
        errCount++
      }
    } catch (e) {
      console.error('[mediaManagerRename.execRename] request failed', e)
      fileRenameStatus.value = { ...fileRenameStatus.value, [n.path]: 'error' }
      // A rate limit resolves to nothing (its toast says it), but each file in
      // the error list still needs a reason.
      const reason = mediaManagerErrorMessage(e?.message) || _t('common.apiError.rate_limited')
      errors.push({ oldName: n.oldName, newName: n.name, path: n.path, reason })
      errCount++
    }
  }
  if (historyItems.length > 0) {
    renameHistory.value.unshift({
      timestamp: Date.now(),
      cat: activeCat.value,
      tmdbTitle: selectedTmdb.value?.title || '',
      items: historyItems,
    })
    _saveRenameHistory()
  }
  endProgress()
  setTimeout(() => {
    fileRenameStatus.value = {}
  }, 2000)
  // Those for other files were generated meanwhile.
  const done = new Set(toRename.map(n => n.path))
  newNames.value = newNames.value.filter(n => n.path && !done.has(n.path))
  expandedMode.value = false
  if (errCount > 0) {
    renameErrors.value = errors
    showRenameErrorsModal.value = true
    showToast(_t('mediaManager.renameResult', { ok, errors: errCount }), TOAST_TYPE.ERR)
  } else {
    showToast(_t('mediaManager.filesRenamed', { count: ok }), TOAST_TYPE.OK)
  }
  // Resync from disk so subsequent moves use fresh paths. The in-place
  // updates above keep the row order stable mid-batch, but file/folder
  // names on the NAS are the source of truth for any next operation.
  if (ok > 0) loadFiles()
}

// ─── UNDO RENAME ───
export async function undoRename(historyIdx) {
  const entry = renameHistory.value[historyIdx]
  if (!entry?.items?.length) return
  const confirmed = await mkConfirm({
    title: _t('common.confirmTitle.cancel'),
    message: _t('mediaManager.cancelRenameConfirm', { count: entry.items.length }),
    variant: 'warn',
  })
  if (!confirmed) return
  setProgress(5)
  // Revert every file in ONE batch request: the backend handles the whole list
  // and returns one result per item (same order). Firing one request per file
  // used to trip the 120/min rate limit (429) and leave the undo half-applied.
  const items = entry.items.map(it => ({
    old_path: it.newPath || it.path.replace(/[^/]+$/, it.newName),
    new_name: it.oldName,
    expected: it.state,
  }))
  let results = []
  try {
    const res = await apiFetch('/api/media/rename-batch', {
      method: 'POST',
      body: JSON.stringify({ items, cat: entry.cat }),
    })
    const body = await res.json()
    if (Array.isArray(body)) results = body
  } catch {
    /* network / 429 → results stays empty, the whole entry is kept below */
  }
  endProgress()
  // Keep the items that could NOT be reverted so the undo stays available for a
  // retry; only drop the history entry once everything is restored.
  const failed = entry.items.filter((_, i) => !results[i]?.success)
  const ok = entry.items.length - failed.length
  if (failed.length) entry.items = failed
  // By entry: a rename recorded meanwhile has shifted the positions.
  else renameHistory.value = renameHistory.value.filter(e => e !== entry)
  _saveRenameHistory()
  new Set(results.filter(r => r.error).map(r => mediaManagerErrorMessage(r.error))).forEach(
    reason => showToast(reason, TOAST_TYPE.ERR, 8000),
  )
  showToast(
    failed.length === 0
      ? _t('mediaManager.filesRestored', { count: ok })
      : _t('mediaManager.partialResult', { ok, errors: failed.length }),
    failed.length === 0 ? TOAST_TYPE.OK : TOAST_TYPE.ERR,
  )
  loadFiles()
}
export function clearRenameHistory() {
  renameHistory.value = []
  _saveRenameHistory()
  showToast(_t('mediaManager.historyCleared'), TOAST_TYPE.OK)
}

// Drag-to-reorder (colonne right uniquement)
export function dStart(i) {
  dragSources.value = [] // a name is held, no file
  dragSrc.value = i
}
// The names move, the files stay: each one is shown, and renamed, as the file on its row.
export function dDrop(toI) {
  const from = dragSrc.value
  dragSrc.value = null
  if (from === null || from === toI) return
  const rows = newNames.value.map(n => ({ path: n.path, name: n.oldName }))
  const names = [...newNames.value]
  names.splice(toI, 0, ...names.splice(from, 1))
  newNames.value = names.map((n, i) => ({
    ...(rows[i].path ? _givenTo(n, rows[i]) : { ...n, path: '', oldName: '' }),
    mismatch: false,
    mismatchStrong: false,
  }))
}
export function removeRight(i) {
  newNames.value.splice(i, 1)
}
export function clearRight() {
  takeTurn('names') // or those still being generated would come back
  newNames.value = []
}
