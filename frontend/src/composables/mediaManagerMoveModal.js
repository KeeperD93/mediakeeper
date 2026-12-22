import { computed } from 'vue'
import {
  apiGet,
  apiFetch,
  showToast,
  _t,
  CATS,
  activeCat,
  subPath,
  moveSources,
  modalMoveShow,
  moveCat,
  movePath,
  moveFolders,
  moveSearchQ,
  moveSelectedPath,
  moveLoading,
  moveManualPath,
  moveHistory,
  _saveMoveHistory,
  modalRenameFolderShow,
  renameFolderCurrent,
  renameFolderValue,
  setProgress,
  endProgress,
} from './mediaManagerState'
import { loadFiles, checkedFiles, shownPlace } from './mediaManagerNavigation'
import { fetchListing } from './mediaManagerListing'
import { _checkAndMove } from './mediaManagerMove'
import { toastFolderMerged } from './mediaManagerFolderModal'
import { sanitize } from './mediaManagerHelpers'
import { mediaManagerErrorMessage } from './mediaManagerErrors'
import { TOAST_TYPE } from '@/constants/toast'
import { FILE_TYPE } from '@/constants/mediaManager'
import { useConfirm } from '@/composables/useConfirm'

const mkConfirm = useConfirm()

// Nom du dossier parent du fichier/dossier en cours de déplacement.
// Sert à suggérer un dossier homonyme au niveau de la cat de destination.
export const suggestedParentName = computed(() => {
  const segs = (moveSources.value[0]?.path ?? '').split('/').filter(Boolean)
  return segs.length >= 2 ? segs[segs.length - 2] : ''
})

function _stripYear(name) {
  return name.replace(/\s*\(\d{4}\)\s*$/, '').trim()
}

// Dossier visible au niveau courant qui matche le parent du fichier
// source. Stratégie mixte : on tente d'abord un match exact (nom +
// année comme « Urgences (1994) »). Si rien, on retombe sur un match
// approximatif où l'année « (YYYY) » est ignorée des deux côtés —
// signalé par `exact: false` pour l'UI.
export const suggestedMoveFolder = computed(() => {
  const name = suggestedParentName.value
  if (!name) return null
  const norm = name.toLowerCase()
  const exact = moveFolders.value.find(f => f.name.toLowerCase() === norm)
  if (exact) return { folder: exact, exact: true }
  const baseSrc = _stripYear(name).toLowerCase()
  if (!baseSrc) return null
  const approx = moveFolders.value.find(f => _stripYear(f.name).toLowerCase() === baseSrc)
  return approx ? { folder: approx, exact: false } : null
})

export const moveFoldersFiltered = computed(() => {
  const suggestedPath = suggestedMoveFolder.value?.folder?.path || null
  let list = moveFolders.value
  if (suggestedPath) list = list.filter(f => f.path !== suggestedPath)
  if (!moveSearchQ.value) return list
  const q = moveSearchQ.value.toLowerCase()
  return list.filter(f => f.name.toLowerCase().includes(q))
})
export const moveBreadcrumbs = computed(() =>
  movePath.value ? movePath.value.split('/').filter(Boolean) : [],
)
export const canMoveMulti = computed(() => checkedFiles.value.length > 0)

export function openMoveModal(f) {
  _openMoveCommon([f])
}
export function openMoveModalMulti() {
  _openMoveCommon(checkedFiles.value)
}

async function _openMoveCommon(sources) {
  moveSources.value = sources
  moveCat.value = activeCat.value
  movePath.value = ''
  moveSelectedPath.value = null
  moveSearchQ.value = ''
  moveManualPath.value = ''
  modalMoveShow.value = true
  await _loadMoveFolders()
}

// Aperçu du chemin absolu de destination (utilisé en bas de la modale).
// Si rien n'est sélectionné, on retombe sur le path courant de la
// catégorie active afin que l'utilisateur voie où il atterrira.
export const moveTargetPreview = computed(() => moveSelectedPath.value || '')

// Nombre de fichiers à déplacer pour cette ouverture de modale.
// Sert à afficher un chip d'indication dans le header.
export const moveSourcesCount = computed(() => moveSources.value.length)

// Destinations utilisées récemment (max 5, dédupliquées). Affichées en
// tête de liste pour accélérer les déplacements répétés.
export const recentMoveDestinations = computed(() => {
  const seen = new Set()
  const out = []
  for (const entry of moveHistory.value) {
    if (!entry?.dest || seen.has(entry.dest)) continue
    seen.add(entry.dest)
    out.push(entry.dest)
    if (out.length >= 5) break
  }
  return out
})

// Bascule la modale sur la cat + le sous-chemin correspondant à un
// chemin absolu (recent ou saisie manuelle). Si le path n'appartient à
// aucune catégorie connue, on le sélectionne tel quel.
export async function jumpToAbsolutePath(absPath) {
  if (!absPath) return
  const trimmed = absPath.replace(/\/+$/, '')
  for (const cat of CATS.value) {
    if (!cat.path) continue
    const root = cat.path.replace(/\/+$/, '')
    if (trimmed === root) {
      moveCat.value = cat.key
      movePath.value = ''
      moveSelectedPath.value = trimmed
      moveSearchQ.value = ''
      await _loadMoveFolders()
      return
    }
    if (trimmed.startsWith(root + '/')) {
      moveCat.value = cat.key
      movePath.value = trimmed.slice(root.length + 1)
      moveSelectedPath.value = trimmed
      moveSearchQ.value = ''
      await _loadMoveFolders()
      return
    }
  }
  // Pas de catégorie correspondante — on accepte tel quel.
  moveSelectedPath.value = trimmed
}

// Saisie manuelle d'un chemin absolu : on tente de naviguer dessus
// puis on vide le champ. Toast d'erreur si chemin vide.
export async function applyManualPath() {
  const raw = (moveManualPath.value || '').trim()
  if (!raw) {
    showToast(_t('mediaManager.manualPathEmpty'), TOAST_TYPE.ERR)
    return
  }
  await jumpToAbsolutePath(raw)
  moveManualPath.value = ''
}
// As in the main list, only the last folder opened may show its content.
let _lastRequest = 0
async function _loadMoveFolders() {
  const request = ++_lastRequest
  moveLoading.value = true
  let folders = []
  try {
    const { items } = await fetchListing(moveCat.value, movePath.value)
    folders = items.filter(f => f.type === FILE_TYPE.FOLDER)
  } catch (e) {
    console.error('[mediaManagerMoveModal.loadMoveFolders] folder not listed', e)
    if (request === _lastRequest) showToast(mediaManagerErrorMessage(e?.message), TOAST_TYPE.ERR)
  }
  if (request !== _lastRequest) return
  moveFolders.value = folders
  moveLoading.value = false
}
export async function moveChangeCat(key) {
  moveCat.value = key
  movePath.value = ''
  moveSelectedPath.value = null
  moveSearchQ.value = ''
  await _loadMoveFolders()
}
export async function moveEnterFolder(path, name) {
  movePath.value = path ? `${path}/${name}` : name
  moveSelectedPath.value = null
  moveSearchQ.value = ''
  await _loadMoveFolders()
}
export async function moveNavTo(idx) {
  movePath.value = moveBreadcrumbs.value.slice(0, idx + 1).join('/')
  moveSelectedPath.value = null
  moveSearchQ.value = ''
  await _loadMoveFolders()
}
export async function moveNavRoot() {
  movePath.value = ''
  moveSelectedPath.value = null
  moveSearchQ.value = ''
  await _loadMoveFolders()
}
export function movePickFolder(pathOrAbsolute, name) {
  if (pathOrAbsolute && pathOrAbsolute.startsWith('/')) moveSelectedPath.value = pathOrAbsolute
  else moveSelectedPath.value = pathOrAbsolute ? `${pathOrAbsolute}/${name}` : name
}
export async function movePickCurrent() {
  const cat = moveCat.value
  const sub = movePath.value
  const path = await _resolveMoveAbsolutePath()
  // Another folder opened meanwhile is not the one picked.
  if (moveCat.value === cat && movePath.value === sub) moveSelectedPath.value = path
}
export function closeMoveModal() {
  modalMoveShow.value = false
  moveSources.value = []
}

// Absolute path of the folder the move modal shows when called: where "Drop
// here" and the in-modal "create folder" action land.
async function _resolveMoveAbsolutePath() {
  const cat = CATS.value.find(c => c.key === moveCat.value)
  const sub = movePath.value
  let root = cat?.path ?? ''
  try {
    root = (await apiGet(`/api/media/rootpath/${moveCat.value}`))?.path ?? root
  } catch {
    /* silent: the tab's own path is the same one */
  }
  root = root.replace(/\/$/, '')
  return root && sub ? `${root}/${sub}` : root
}

// Create a folder at the location currently navigated in the move modal,
// then refresh the listing and auto-select the new folder as destination so
// the user just has to confirm with the footer "Move here" button.
export async function createMoveFolder(rawName) {
  const name = sanitize((rawName || '').trim())
  if (!name) {
    showToast(_t('mediaManager.folderNameRequired'), TOAST_TYPE.ERR)
    return false
  }
  if (moveFolders.value.some(f => f.name.toLowerCase() === name.toLowerCase())) {
    showToast(_t('mediaManager.folderAlreadyExists', { name }), TOAST_TYPE.ERR)
    return false
  }
  const parentPath = await _resolveMoveAbsolutePath()
  if (!parentPath) {
    showToast(mediaManagerErrorMessage(), TOAST_TYPE.ERR)
    return false
  }
  try {
    const res = await apiFetch('/api/media/create-folders', {
      method: 'POST',
      body: JSON.stringify({ folders: [{ parent_path: parentPath, folder_name: name }] }),
    })
    const data = await res.json()
    const entry = data?.results?.[0] || null
    if (!entry || entry.error) {
      console.error('[mediaManagerMoveModal.createMoveFolder] backend error', entry?.error)
      showToast(mediaManagerErrorMessage(entry?.error), TOAST_TYPE.ERR)
      return false
    }
    if (entry.already_existed) {
      showToast(_t('mediaManager.folderAlreadyExists', { name }), TOAST_TYPE.ERR)
      return false
    }
    await _loadMoveFolders()
    moveSelectedPath.value = entry.path || `${parentPath.replace(/\/$/, '')}/${name}`
    showToast(_t('mediaManager.folderCreated', { name }), TOAST_TYPE.OK)
    return true
  } catch (e) {
    console.error('[mediaManagerMoveModal.createMoveFolder] request failed', e)
    showToast(mediaManagerErrorMessage(e?.message), TOAST_TYPE.ERR)
    return false
  }
}

export async function execMove() {
  const dest = moveSelectedPath.value
  const filesToMove = moveSources.value
  if (!dest || !filesToMove.length) return
  closeMoveModal()
  await _checkAndMove(filesToMove, dest)
}

// ─── MOVE HISTORY UNDO ───
export async function undoMove(histIdx) {
  const entry = moveHistory.value[histIdx]
  if (!entry?.items?.length) return
  const confirmed = await mkConfirm({
    title: _t('common.confirmTitle.cancel'),
    message: _t('mediaManager.cancelMoveConfirm', { count: entry.items.length }),
    variant: 'warn',
  })
  if (!confirmed) return
  setProgress(5)
  let ok = 0,
    err = 0
  const results = await Promise.allSettled(
    entry.items.map((item, i) => {
      setProgress(5 + 90 * ((i + 1) / entry.items.length))
      const oldDir = item.oldPath.split('/').slice(0, -1).join('/')
      return apiFetch('/api/media/move', {
        method: 'POST',
        body: JSON.stringify({ src_path: item.newPath, dest_folder: oldDir }),
      }).then(r => r.json())
    }),
  )
  const left = []
  const reasons = new Set()
  results.forEach((r, i) => {
    if (r.status === 'fulfilled' && !r.value?.error) {
      ok++
      return
    }
    err++
    left.push(entry.items[i])
    reasons.add(mediaManagerErrorMessage(r.value?.error || r.reason?.message))
  })
  endProgress()
  if (ok > 0) {
    // What could not go back stays in the history, to be undone later.
    if (left.length) entry.items = left
    // By entry: a move recorded meanwhile has shifted the positions.
    else moveHistory.value = moveHistory.value.filter(e => e !== entry)
    _saveMoveHistory()
  }
  reasons.forEach(reason => reason && showToast(reason, TOAST_TYPE.ERR, 8000))
  showToast(
    err === 0
      ? _t('mediaManager.filesRestored', { count: ok })
      : _t('mediaManager.partialResult', { ok, errors: err }),
    err === 0 ? TOAST_TYPE.OK : TOAST_TYPE.ERR,
  )
  loadFiles()
}
export function clearMoveHistory() {
  moveHistory.value = []
  _saveMoveHistory()
  showToast(_t('mediaManager.historyCleared'), TOAST_TYPE.OK)
}

// ─── RENOMMER DOSSIER (simple) ───
export function openRenameFolderModal() {
  if (!subPath.value) return
  renameFolderCurrent.value = subPath.value.split('/').pop()
  renameFolderValue.value = renameFolderCurrent.value
  modalRenameFolderShow.value = true
}
export async function execRenameFolder() {
  const newName = renameFolderValue.value.trim()
  if (!newName || newName === renameFolderCurrent.value) {
    modalRenameFolderShow.value = false
    return
  }
  modalRenameFolderShow.value = false
  setProgress(40)
  const place = shownPlace.value
  try {
    const res = await apiFetch('/api/media/rename-folder', {
      method: 'POST',
      body: JSON.stringify({ cat: activeCat.value, subpath: subPath.value, new_name: newName }),
    })
    const d = await res.json()
    endProgress()
    if (d.error) {
      console.error('[mediaManagerMoveModal.execRenameFolder] backend error', d.error)
      showToast(mediaManagerErrorMessage(d.error), TOAST_TYPE.ERR)
    } else {
      if (shownPlace.value === place)
        subPath.value = [...subPath.value.split('/').slice(0, -1), newName].join('/')
      if (d.merged) toastFolderMerged(newName)
      else showToast(_t('mediaManager.folderRenamed', { name: newName }), TOAST_TYPE.OK)
    }
    loadFiles()
  } catch {
    endProgress()
    showToast(_t('mediaManager.renameError'), TOAST_TYPE.ERR)
  }
}
