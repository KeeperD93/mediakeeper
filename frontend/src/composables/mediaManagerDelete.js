import {
  apiPost,
  showToast,
  _t,
  filtered,
  checked,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { loadFiles } from './mediaManagerNavigation'
import { mediaManagerErrorMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'
import { useConfirm } from '@/composables/useConfirm'

const mkConfirm = useConfirm()

// Named as on its row: from "All", two files of one name differ by their tab.
function _label(f) {
  const name = f._catLabel ? `${f.name} (${f._catLabel})` : f.name
  return f.type === FILE_TYPE.FOLDER ? _t('mediaManager.folderNamed', { name }) : name
}

// What these folders hold, in a sentence: the list shows neither their inside
// nor every kind of file.
async function _contentsOf(folders) {
  try {
    const { files, hidden, complete } = await apiPost('/api/media/folder-contents', {
      paths: folders.map(f => f.path),
    })
    const counted = _t(
      hidden ? 'mediaManager.folderContentsHidden' : 'mediaManager.folderContents',
      { count: files, hidden },
      files,
    )
    return complete ? counted : `${counted} ${_t('mediaManager.folderContentsPartial')}`
  } catch (e) {
    console.error('[mediaManagerDelete.contentsOf] folders not counted', e)
    return _t('mediaManager.folderContentsUnknown')
  }
}

// ``targets`` are the entries themselves: whatever the list becomes while the
// question is on screen, what it names is what goes away.
async function _askAndDelete(targets) {
  const folders = targets.filter(f => f.type === FILE_TYPE.FOLDER)
  const ok = await mkConfirm({
    title: _t('common.confirmTitle.delete'),
    message: _t('mediaManager.confirmDelete', { count: targets.length }, targets.length),
    items: targets.map(_label),
    detail: folders.length
      ? { pending: _t('mediaManager.countingFiles'), text: _contentsOf(folders) }
      : undefined,
    variant: 'danger',
    confirmLabel: _t('common.delete'),
  })
  if (!ok) return
  setProgress(30)
  try {
    const { results } = await apiPost('/api/media/delete-batch', {
      paths: targets.map(f => f.path),
    })
    _tellResults(results)
  } catch (e) {
    console.error('[mediaManagerDelete.askAndDelete] request failed', e)
    showToast(mediaManagerErrorMessage(e?.message), TOAST_TYPE.ERR)
  }
  endProgress()
  // After a failure too: a deletion that ran out of time may have been done.
  loadFiles()
}

function _tellResults(results) {
  const errors = results.filter(r => r.error).map(r => r.error)
  if (!errors.length) {
    showToast(_t('mediaManager.deleted'), TOAST_TYPE.OK)
    return
  }
  console.error('[mediaManagerDelete.tellResults] backend errors', errors)
  new Set(errors.map(mediaManagerErrorMessage)).forEach(reason =>
    showToast(reason, TOAST_TYPE.ERR, 8000),
  )
  if (results.length > 1)
    showToast(
      _t('mediaManager.deletedPartial', {
        ok: results.length - errors.length,
        errors: errors.length,
      }),
      TOAST_TYPE.WARN,
    )
}

export function deleteFile(f) {
  return _askAndDelete([f])
}

export async function deleteSelected() {
  const selected = [...checked.value].map(i => filtered.value[i]).filter(Boolean)
  if (selected.length) await _askAndDelete(selected)
}
