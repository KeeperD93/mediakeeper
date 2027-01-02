<template>
  <div class="cinema-mm mk-page-root">
    <div class="mm-content">
      <MMCatTabs />
      <div class="mm-main">
        <MMFileList ref="fileListComp" @scroll="onLeftScroll" />
        <MMTmdbPanel ref="tmdbPanelComp" @open-config="openConfig" />
        <MMRenamePanel ref="renamePanelComp" @scroll="onRightScroll" />
      </div>
    </div>
    <MMModals v-model:show-history-modal="showHistoryModal" />
    <MMConfigPanels ref="configPanelsComp" v-model:show-config-panel="showConfigPanel" />
  </div>
</template>

<script setup>
import { ref, provide, onMounted, onUnmounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMediaManager, CATS } from '@/composables/useMediaManager'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import MMCatTabs from '@/components/media-manager/MMCatTabs.vue'
import MMFileList from '@/components/media-manager/MMFileList.vue'
import MMTmdbPanel from '@/components/media-manager/MMTmdbPanel.vue'
import MMRenamePanel from '@/components/media-manager/MMRenamePanel.vue'
import MMModals from '@/components/media-manager/MMModals.vue'
import MMConfigPanels from '@/components/media-manager/MMConfigPanels.vue'

const {
  activeCat,
  checked,
  subPath,
  newNames,
  naming,
  checkedFiles,
  checkedDirs,
  setCat,
  navRoot,
  navBack,
  leavePage,
  loadFiles,
  deleteSelected,
  autoSearch,
  renameHistory,
  loadCategories,
  loadReleaseTags,
  loadNaming,
} = useMediaManager()

const { t } = useI18n()
const { showToast } = useToast()
const showHistoryModal = ref(false)
provide('mmCtx', { showHistoryModal })

const fileListComp = ref(null)
const renamePanelComp = ref(null)
const tmdbPanelComp = ref(null)
const configPanelsComp = ref(null)
const showConfigPanel = ref(false)

function openConfig(tab = 'naming') {
  configPanelsComp.value?.openConfigPanel(tab)
}

let _scrollSyncing = false
function onLeftScroll(scrollTop) {
  if (_scrollSyncing || !newNames.value.length) return
  const rightEl = renamePanelComp.value?.rightListRef
  if (rightEl) {
    _scrollSyncing = true
    rightEl.scrollTop = scrollTop
    _scrollSyncing = false
  }
}
function onRightScroll(scrollTop) {
  if (_scrollSyncing || !newNames.value.length) return
  const leftEl = fileListComp.value?.fileListRef
  if (leftEl) {
    _scrollSyncing = true
    leftEl.scrollTop = scrollTop
    _scrollSyncing = false
  }
}

// The "New names" column has its own keys: pressed there, none may reach the files.
const inNamesColumn = e => renamePanelComp.value?.$el.contains(e.target)

function onKeyDown(e) {
  if (isKeyboardTrapped() || inNamesColumn(e)) return
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return
  if (e.key === 'Delete' || e.key === 'Backspace') {
    e.preventDefault()
    const deletes = e.key === 'Delete'
    // Held down, the key would do, or say, the same again and again.
    if (e.repeat || (deletes ? !checked.value.size : !subPath.value)) return
    // Beside names, there or on their way, it may be meant for them, and the
    // application ticks the files by itself.
    if (newNames.value.length || naming.value)
      showToast(
        t(deletes ? 'mediaManager.deleteKeyBesideNames' : 'mediaManager.backspaceBesideNames'),
        TOAST_TYPE.INFO,
      )
    else if (deletes) deleteSelected()
    else navBack()
  } else if (e.key === 'Escape') {
    if (subPath.value) navRoot()
    else checked.value = new Set()
  } else if (e.key === 'ArrowLeft') {
    const idx = CATS.value.findIndex(c => c.key === activeCat.value)
    if (idx > 0) setCat(CATS.value[idx - 1].key)
  } else if (e.key === 'ArrowRight') {
    const idx = CATS.value.findIndex(c => c.key === activeCat.value)
    if (idx < CATS.value.length - 1) setCat(CATS.value[idx + 1].key)
  }
}

watch([checkedFiles, checkedDirs, subPath], () => {
  autoSearch(tmdbPanelComp.value?.tmdbQRef)
})

function purgeOldHistory() {
  const cutoff = Date.now() - 7 * 24 * 60 * 60 * 1000
  const before = renameHistory.value.length
  renameHistory.value = renameHistory.value.filter(e => e.timestamp > cutoff)
  if (renameHistory.value.length !== before)
    try {
      localStorage.setItem('mk_rename_history', JSON.stringify(renameHistory.value))
    } catch {
      /* silent: localStorage quota/privacy mode → skip persist */
    }
}

onMounted(async () => {
  // Before any wait: added after the page is left, it would stay for good and act
  // on the files of the media manager from every other page.
  document.addEventListener('keydown', onKeyDown)
  purgeOldHistory()
  loadReleaseTags()
  loadNaming()
  await loadCategories()
  loadFiles()
})
onUnmounted(() => {
  document.removeEventListener('keydown', onKeyDown)
  leavePage()
})
</script>
