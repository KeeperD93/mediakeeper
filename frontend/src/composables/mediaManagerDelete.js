import {
  apiPost,
  showToast,
  _t,
  filtered,
  checked,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { loadFiles, takeOut } from './mediaManagerNavigation'
import { countContents } from './mediaManagerListing'
import { mediaManagerErrorMessage, mediaManagerFailureMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'
import { useConfirm } from '@/composables/useConfirm'

const mkConfirm = useConfirm()

// Named as on its row: from "All", two files of one name differ by their tab.
function _label(f) {
  const name = f._catLabel ? `${f.name} (${f._catLabel})` : f.name
  return f.type === FILE_TYPE.FOLDER ? _t('mediaManager.folderNamed', { name }) : name
}

// ``targets`` are the entries themselves: whatever the list becomes while the
// question is on screen, what it names is what goes away.
async function _askAndDelete(targets) {
  const folders = targets.filter(f => f.type === FILE_TYPE.FOLDER).map(f => f.path)
  const counted = folders.length ? countContents(folders) : null
  const ok = await mkConfirm({
    title: _t('common.confirmTitle.delete'),
    message: _t('mediaManager.confirmDelete', { count: targets.length }, targets.length),
    items: targets.map(_label),
    detail: counted && {
      pending: _t('mediaManager.countingFiles'),
      text: counted.then(c => c.sentence),
    },
    variant: 'danger',
    confirmLabel: _t('common.delete'),
  })
  if (!ok) return
  setProgress(30)
  let isSure = false
  try {
    // The number the user agreed to: with another one by now, nothing is deleted.
    const { error, results } = await apiPost('/api/media/delete-batch', {
      paths: targets.map(f => f.path),
      expected_files: (await counted)?.files,
    })
    if (error) showToast(mediaManagerErrorMessage(error), TOAST_TYPE.ERR, 8000)
    else {
      _tellResults(results)
      isSure = results.every(r => !r.error)
    }
  } catch (e) {
    console.error('[mediaManagerDelete.askAndDelete] request failed', e)
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR, 8000)
  }
  endProgress()
  if (isSure) takeOut(new Set(targets.map(f => f.path)))
  // After a failure: a deletion that ran out of time may have been done.
  else loadFiles()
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
