import { onScopeDispose, ref, shallowReactive, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@/composables/useToast'
import { useRectLasso } from '@/composables/useRectLasso'
import { TOAST_TYPE } from '@/constants/toast'
import { useMediaManager } from '@/composables/useMediaManager'
import { renameOrAsk } from '@/composables/mediaManagerMerge'
import { baseName } from '@/composables/mediaManagerHelpers'
import { mediaManagerErrorMessage } from '@/composables/mediaManagerErrors'
import { rootZoom } from '@/utils/zoom'

/**
 * Groups all UI-only state/behaviour that would otherwise bloat
 * MMFileList: lasso-selection rectangle (delegated to ``useRectLasso``),
 * context menu, inline rename modal, and quality-score popup with
 * penalty detection.
 *
 * The caller passes the scroll container ref + the visible filtered
 * items ref so the lasso can resolve indices against the current view.
 */
export function useMMFileListUI({ fileListRef, filtered, checked }) {
  const { t } = useI18n()
  const { showToast } = useToast()
  const {
    loadFiles,
    applyRenameInPlace,
    computeQualityScore,
    openFileMeta,
    openMoveModal,
    deleteFile,
  } = useMediaManager()

  // ── Lasso rectangle ──
  // Rows are uniform-height, so the lasso resolves selection through
  // ROW_H math instead of querying individual row rects — that keeps
  // virtualized (off-screen) rows reachable too.
  const ROW_H = 36
  const _selectionBeforeLasso = ref(null)

  const { isDragging: lassoDragging, rectStyle: lassoStyle } = useRectLasso({
    container: fileListRef,
    excludeSelector: '.mm-file-row, button, input',
    hitTest: ({ y1, y2 }) => {
      if (_selectionBeforeLasso.value === null) {
        _selectionBeforeLasso.value = new Set(checked.value)
      }
      const total = filtered.value.length
      if (!total) return []
      // Container has gutter padding (design tokens) that offsets the
      // first row's top by ``paddingTop`` — subtract it before mapping
      // y → row index, otherwise the lasso is one row off near the
      // bottom of every drag.
      const el = fileListRef.value
      const padTop = el ? parseFloat(getComputedStyle(el).paddingTop) || 0 : 0
      const adjY1 = Math.max(0, y1 - padTop)
      const adjY2 = Math.max(0, y2 - padTop)
      const firstIdx = Math.max(0, Math.floor(adjY1 / ROW_H))
      const lastIdx = Math.min(total - 1, Math.floor(adjY2 / ROW_H))
      const ids = []
      for (let i = firstIdx; i <= lastIdx; i++) ids.push(i)
      return ids
    },
    onSelect: ids => {
      checked.value = new Set(ids)
    },
    onCancel: () => {
      // ESC → restore the selection that was active before the drag.
      if (_selectionBeforeLasso.value) checked.value = new Set(_selectionBeforeLasso.value)
      _selectionBeforeLasso.value = null
    },
  })

  // Reset the pre-lasso snapshot once the drag finishes normally.
  watch(lassoDragging, dragging => {
    if (!dragging) _selectionBeforeLasso.value = null
  })

  // ── Context menu + inline rename modal ──
  const ctxMenu = shallowReactive({ show: false, x: 0, y: 0, file: null })
  const inlineRename = ref({ show: false, file: null, value: '' })

  function openCtxMenu(e, f) {
    // admin zoom: divide the final position by the factor (utils/zoom).
    const z = rootZoom()
    Object.assign(ctxMenu, { show: true, x: e.clientX / z, y: e.clientY / z, file: f })
    document.addEventListener('mousedown', closeOutside)
    document.addEventListener('keydown', onMenuKey, true)
  }
  function closeCtxMenu() {
    ctxMenu.show = false
    document.removeEventListener('mousedown', closeOutside)
    document.removeEventListener('keydown', onMenuKey, true)
  }
  function closeOutside(e) {
    if (!e.target.closest('.mm-ctx-menu')) closeCtxMenu()
  }
  // The page's shortcuts act on the ticked files: while the menu is open, they
  // must not pass for an order about its own file.
  function onMenuKey(e) {
    if (!['Delete', 'Backspace', 'Escape', 'ArrowLeft', 'ArrowRight'].includes(e.key)) return
    e.preventDefault()
    e.stopPropagation()
    if (e.key === 'Delete') ctxDelete()
    else closeCtxMenu()
  }
  onScopeDispose(closeCtxMenu)

  // Closes the menu and gives the file it was opened on. The list may have
  // reloaded behind it: a file that left is refused, never swapped for a neighbour.
  function takeCtxFile() {
    const { file } = ctxMenu
    closeCtxMenu()
    const listed =
      filtered.value.find(f => (f.origin ?? f) === (file.origin ?? file)) ??
      filtered.value.find(f => f.path === file.path && !f.origin)
    if (listed) return listed
    showToast(t('mediaManager.noLongerListed', { name: file.name }), TOAST_TYPE.WARN)
    return null
  }

  function ctxRename() {
    const file = takeCtxFile()
    if (file) inlineRename.value = { show: true, file, value: file.name }
  }

  async function submitInlineRename() {
    const { file, value } = inlineRename.value
    const newName = value.trim()
    if (!newName || newName === file.name) {
      inlineRename.value.show = false
      return
    }
    inlineRename.value.show = false
    try {
      const data = await renameOrAsk('rename', { old_path: file.path, new_name: newName })
      if (!data) return
      if (data.error) {
        console.error('[useMMFileListUI.submitInlineRename] backend error', data.error)
        showToast(mediaManagerErrorMessage(data.error), TOAST_TYPE.ERR)
      } else {
        const name = baseName(data.new_path)
        if (!data.merged) showToast(t('mediaManager.renamed', { name }), TOAST_TYPE.OK)
        applyRenameInPlace(file.path, data.new_path)
      }
    } catch (e) {
      console.error('[useMMFileListUI.submitInlineRename] request failed', e)
      showToast(mediaManagerErrorMessage(e?.message), TOAST_TYPE.ERR)
    }
    // From the disk, after a failure too: a merge may have moved part of a folder.
    loadFiles()
  }

  function ctxMove() {
    const file = takeCtxFile()
    if (file) openMoveModal(file)
  }
  function ctxInfo() {
    const file = takeCtxFile()
    if (file) openFileMeta(file)
  }
  function ctxDelete() {
    const file = takeCtxFile()
    if (file) deleteFile(file)
  }

  // ── Quality score popup with penalty breakdown ──
  const qualityPopup = ref({ visible: false, score: 0, penalties: [], x: 0, y: 0 })

  function showQualityPopup(e, f) {
    const score = computeQualityScore(f.name)
    const n = f.name.replace(/\.[^.]+$/, '')
    const penalties = []
    // Penalties carry an i18n key (translated in MMQualityPopup), not a label.
    if (!/\b(480p|720p|1080p|2160p|4K|UHD)\b/i.test(f.name))
      penalties.push({ points: 20, key: 'missingResolution' })
    if (!/\b(19|20)\d{2}\b/.test(f.name) && !/[Ss]\d{1,2}[Ee]\d{1,2}|\d{1,2}x\d{2}/.test(n))
      penalties.push({ points: 15, key: 'missingYearEpisode' })
    if (/[-_.]{3,}/.test(n)) penalties.push({ points: 10, key: 'tripleSeparators' })
    if (/\s{2,}/.test(n)) penalties.push({ points: 10, key: 'doubleSpaces' })
    if (/_{2,}/.test(n)) penalties.push({ points: 10, key: 'doubleUnderscores' })
    if ((n.match(/\./g) || []).length > 3) penalties.push({ points: 15, key: 'tooManyDots' })
    if (f.name.length > 180) penalties.push({ points: 10, key: 'nameTooLong' })
    if (!/\b(x264|x265|H\.?264|H\.?265|HEVC|AVC|VP9|AV1)\b/i.test(f.name))
      penalties.push({ points: 5, key: 'missingVideoCodec' })
    if (!/\b(DTS|Atmos|TrueHD|EAC3|AC3|AAC|FLAC|MP3)\b/i.test(f.name))
      penalties.push({ points: 5, key: 'missingAudioCodec' })
    // admin zoom: clamp in viewport space, then divide the final position by
    // the factor (utils/zoom).
    const z = rootZoom()
    let x = e.clientX - 120,
      y = e.clientY + 16
    if (x < 10) x = 10
    if (y + 180 > window.innerHeight) y = e.clientY - 180
    qualityPopup.value = { visible: true, score, penalties, x: x / z, y: y / z }
  }
  function hideQualityPopup() {
    qualityPopup.value = { ...qualityPopup.value, visible: false }
  }

  return {
    lassoDragging,
    lassoStyle,
    ctxMenu,
    openCtxMenu,
    ctxRename,
    ctxMove,
    ctxInfo,
    ctxDelete,
    inlineRename,
    submitInlineRename,
    qualityPopup,
    showQualityPopup,
    hideQualityPopup,
  }
}
