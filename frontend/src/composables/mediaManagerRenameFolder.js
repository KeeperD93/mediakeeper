import {
  apiPost,
  showToast,
  _t,
  activeCat,
  subPath,
  modalRenameFolderShow,
  renameFolderTarget,
  renameFolderValue,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { loadFiles, isOpen } from './mediaManagerNavigation'
import { toastFolderMerged } from './mediaManagerFolderModal'
import { mediaManagerErrorMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'

// The folder open on screen, kept from here on: the window may still be there
// once another one is.
export function openRenameFolderModal() {
  if (!subPath.value) return
  renameFolderTarget.value = { cat: activeCat.value, sub: subPath.value }
  renameFolderValue.value = subPath.value.split('/').pop()
  modalRenameFolderShow.value = true
}

export async function execRenameFolder() {
  const { cat, sub } = renameFolderTarget.value
  const newName = renameFolderValue.value.trim()
  modalRenameFolderShow.value = false
  if (!newName || newName === sub.split('/').pop()) return
  setProgress(40)
  try {
    const data = await apiPost('/api/media/rename-folder', { cat, subpath: sub, new_name: newName })
    if (data.error) {
      console.error('[mediaManagerRenameFolder.execRenameFolder] backend error', data.error)
      showToast(mediaManagerErrorMessage(data.error), TOAST_TYPE.ERR)
    } else {
      if (isOpen(cat, sub)) subPath.value = [...sub.split('/').slice(0, -1), newName].join('/')
      if (data.merged) toastFolderMerged(newName)
      else showToast(_t('mediaManager.folderRenamed', { name: newName }), TOAST_TYPE.OK)
    }
  } catch (e) {
    console.error('[mediaManagerRenameFolder.execRenameFolder] request failed', e)
    showToast(mediaManagerErrorMessage(e?.message), TOAST_TYPE.ERR)
  }
  endProgress()
  loadFiles()
}
