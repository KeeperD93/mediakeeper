import {
  apiFetch,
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

// What the folders among ``selected`` hold, in a sentence for the question:
// the list shows neither their inside nor every kind of file.
async function _contentsOf(selected) {
  const paths = selected.filter(f => f.type === FILE_TYPE.FOLDER).map(f => f.path)
  if (!paths.length) return ''
  setProgress(30)
  try {
    const { files, hidden, complete } = await apiPost('/api/media/folder-contents', { paths })
    const counted = _t(
      hidden ? 'mediaManager.folderContentsHidden' : 'mediaManager.folderContents',
      { count: files, hidden },
      files,
    )
    return complete ? counted : `${counted} ${_t('mediaManager.folderContentsPartial')}`
  } catch (e) {
    console.error('[mediaManagerDelete.contentsOf] folders not counted', e)
    return _t('mediaManager.folderContentsUnknown')
  } finally {
    endProgress()
  }
}

const _askToDelete = message =>
  mkConfirm({
    title: _t('common.confirmTitle.delete'),
    message,
    variant: 'danger',
    confirmLabel: _t('common.delete'),
  })

export async function deleteFile(f) {
  const contents = await _contentsOf([f])
  const ok = await _askToDelete(
    contents
      ? _t('mediaManager.confirmDeleteFolder', { name: f.name, contents })
      : _t('mediaManager.confirmDelete', { name: f.name }),
  )
  if (!ok) return
  try {
    const res = await apiFetch('/api/media/delete', {
      method: 'POST',
      body: JSON.stringify({ path: f.path }),
    })
    const data = await res.json()
    if (data.error) {
      console.error('[mediaManagerDelete.deleteFile] backend error', data.error)
      showToast(mediaManagerErrorMessage(data.error), TOAST_TYPE.ERR)
    } else {
      showToast(_t('mediaManager.deleted'), TOAST_TYPE.OK)
      loadFiles()
    }
  } catch (e) {
    console.error('[mediaManagerDelete.deleteFile] request failed', e)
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
  const contents = await _contentsOf(selected)
  const question = _t('mediaManager.confirmDeleteBatch', { count: paths.length })
  if (!(await _askToDelete(`${question} ${contents}`.trim()))) return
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
