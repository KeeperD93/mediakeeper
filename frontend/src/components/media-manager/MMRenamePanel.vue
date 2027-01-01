<template>
  <div class="mm-col">
    <div class="mm-col-header">
      <span class="mm-col-title">{{ $t('mediaManager.newNames') }}</span>
      <span class="mm-count">{{ newNames.length || '—' }}</span>
    </div>
    <div class="mm-toolbar mm-toolbar--between">
      <span class="mm-hint">{{ $t('mediaManager.dragToReorder') }}</span>
      <div class="mm-row-flex-tight">
        <button v-if="selectedNew.size > 0" class="mm-btn-sm mm-btn-danger" @click="deleteSelected">
          <Trash2 :size="11" />
          {{ $t('mediaManager.deleteSelected', { n: selectedNew.size }) }}
        </button>
        <button
          class="mm-btn-sm"
          :class="{ 'mm-btn-accent': diffMode }"
          :title="$t('mediaManager.compareMode')"
          @click="diffMode = !diffMode"
        >
          <ArrowLeftRight :size="11" />
          {{ $t('mediaManager.diff') }}
        </button>
        <button class="mm-btn-sm" @click="clearRight">
          <X />
          {{ $t('mediaManager.clear') }}
        </button>
      </div>
    </div>
    <div
      ref="rightListRef"
      class="mm-file-list"
      tabindex="0"
      @scroll="onScroll"
      @keydown.delete.prevent="deleteSelected"
      @keydown.esc.prevent="clearSelection"
    >
      <div v-if="lassoDragging" class="mm-lasso" :style="lassoStyle" />
      <div v-if="!newNames.length" class="mm-state">
        <ChevronRight :size="24" />
        <span>{{ $t('mediaManager.waitingGeneration') }}</span>
      </div>
      <template v-for="(n, i) in newNames" :key="i">
        <div
          class="mm-new-row"
          :class="{
            warn: liveEpCheck[i]?.epMismatch || n.mismatch,
            'warn-strong': liveEpCheck[i]?.seasonMismatch,
            'drag-over-r': dragOverRight === i,
            selected: selectedNew.has(i),
          }"
          draggable="true"
          @dragstart="dStart(i)"
          @dragover.prevent="dragOverRight = i"
          @dragleave="dragOverRight = null"
          @drop.prevent="(dDrop(i), clearSelection(), (dragOverRight = null))"
          @contextmenu.prevent="openRenameCtx($event, n)"
        >
          <span class="mm-drag-handle">⠿</span>
          <span
            v-if="fileRenameStatus[n.path]"
            class="mm-rename-status"
            :class="'st-' + fileRenameStatus[n.path]"
          >
            <MkSpinner v-if="fileRenameStatus[n.path] === 'renaming'" size="sm" inline />
            <Check v-else-if="fileRenameStatus[n.path] === 'done'" :size="10" :stroke-width="3" />
            <X v-else-if="fileRenameStatus[n.path] === 'error'" :size="10" :stroke-width="3" />
          </span>
          <span class="mm-new-idx">{{ String(i + 1).padStart(2, '0') }}</span>
          <span class="mm-new-name" :title="n.name">
            {{ n.ext ? n.name.slice(0, -(n.ext.length + 1)) : n.name }}
          </span>
          <span v-if="isElsewhere(i)" class="mm-new-from" :title="paired[i].oldName">
            ← {{ paired[i].oldName }}
          </span>
          <span v-if="n.ext" class="mm-fext">{{ n.ext }}</span>
          <span v-if="n.category" class="mm-cat-badge" :style="{ background: n.category.color }">
            {{ n.category.label }}
          </span>
          <span
            v-if="liveEpCheck[i]?.seasonMismatch"
            class="mm-warn-badge mm-warn-ep"
            :title="
              $t('mediaManager.seasonMismatchTitle', {
                src: String(liveEpCheck[i].srcSeason).padStart(2, '0'),
                prop: String(liveEpCheck[i].propSeason).padStart(2, '0'),
              })
            "
          >
            ⚠ S{{ String(liveEpCheck[i].srcSeason).padStart(2, '0') }}≠S{{
              String(liveEpCheck[i].propSeason).padStart(2, '0')
            }}
          </span>
          <span
            v-else-if="liveEpCheck[i]?.epMismatch"
            class="mm-warn-badge mm-warn-ep"
            :title="
              $t('mediaManager.epMismatchTitle', {
                src: String(liveEpCheck[i].srcEp).padStart(2, '0'),
                prop: String(liveEpCheck[i].propEp).padStart(2, '0'),
              })
            "
          >
            ⚠ E{{ String(liveEpCheck[i].srcEp).padStart(2, '0') }}→E{{
              String(liveEpCheck[i].propEp).padStart(2, '0')
            }}
          </span>
          <span
            v-else-if="n.isUnknown"
            class="mm-warn-badge"
            :title="$t('mediaManager.notOnTmdbTitle')"
          >
            {{ $t('mediaManager.notOnTmdb') }}
          </span>
          <span
            v-else-if="n.mismatch"
            class="mm-warn-badge"
            :title="$t('mediaManager.uncertainMatch')"
          >
            ?
          </span>
          <button
            class="mm-del-btn mm-copy-btn"
            :title="$t('mediaManager.copyName')"
            @click="copyName(n.name)"
          >
            <Copy />
          </button>
          <button class="mm-del-btn" @click="deleteOne(i)">
            <X />
          </button>
        </div>
        <div v-if="diffMode && n.oldName" class="mm-diff-row">
          <div class="mm-diff-old">
            <span class="mm-diff-label">{{ $t('mediaManager.diffBefore') }}</span>
            <span class="mm-diff-text">{{ n.oldName }}</span>
          </div>
          <div class="mm-diff-new">
            <span class="mm-diff-label">{{ $t('mediaManager.diffAfter') }}</span>
            <template v-for="(chunk, ci) in computeDiff(n.oldName, n.name)" :key="ci">
              <span
                :class="
                  chunk.type === DIFF_TYPE.ADD
                    ? 'mm-diff-add'
                    : chunk.type === DIFF_TYPE.DEL
                      ? 'mm-diff-del'
                      : ''
                "
              >
                {{ chunk.text }}
              </span>
            </template>
          </div>
        </div>
      </template>
    </div>
    <!-- Menu contextuel nom generated -->
    <Teleport to="body">
      <div
        v-if="renameCtx.show"
        class="mm-ctx-menu"
        :style="{ top: renameCtx.y + 'px', left: renameCtx.x + 'px' }"
      >
        <button class="mm-ctx-item mm-ctx-danger" @click="renameCtxDelete">
          <Trash2 :size="13" />
          {{ $t('mediaManager.ctxDelete') }}
        </button>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, computed, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCopy } from '@/composables/useCopy'
import { useMediaManager } from '@/composables/useMediaManager'
import { rootZoom } from '@/utils/zoom'
import { useMMRenamePanelUI } from '@/composables/useMMRenamePanelUI'
import { episodeOf, seasonOfFolder } from '@/composables/mediaManagerEpisodes'
import { numbersInName } from '@/composables/mediaManagerHelpers'
import { pairedNames } from '@/composables/mediaManagerRename'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { ArrowLeftRight, Check, ChevronRight, Copy, Trash2, X } from 'lucide-vue-next'
import { DIFF_TYPE } from '@/constants/mediaManager'
import MkSpinner from '@/components/common/MkSpinner.vue'

const { t } = useI18n()
const { showToast } = useToast()

const {
  newNames,
  fileRenameStatus,
  filtered,
  dStart,
  dDrop,
  removeRight,
  clearRight,
  computeDiff,
} = useMediaManager()

const { copy } = useCopy()
async function copyName(name) {
  if (await copy(name)) showToast(t('mediaManager.nameCopied'), TOAST_TYPE.OK)
}

const diffMode = ref(false)
const dragOverRight = ref(null)
const rightListRef = ref(null)

const {
  lassoDragging,
  lassoStyle,
  selectedNew,
  deleteSelected: _deleteSelected,
  deleteOne: _deleteOne,
  clearSelection,
} = useMMRenamePanelUI({ rightListRef, newNames })

// The button that asks goes away with its name or the selection: the keyboard stays here.
function deleteSelected() {
  _deleteSelected(removeRight)
  rightListRef.value.focus()
}
function deleteOne(i) {
  _deleteOne(i, removeRight)
  rightListRef.value.focus()
}

// ── Menu contextuel ──
const renameCtx = ref({ show: false, x: 0, y: 0, name: null })

function openRenameCtx(e, name) {
  const z = rootZoom() // admin zoom: divide the final position (utils/zoom)
  renameCtx.value = { show: true, x: e.clientX / z, y: e.clientY / z, name }
  document.addEventListener('mousedown', closeRenameCtx)
}
function closeRenameCtx(e) {
  if (e?.target.closest('.mm-ctx-menu')) return
  renameCtx.value.show = false
  document.removeEventListener('mousedown', closeRenameCtx)
}
onUnmounted(closeRenameCtx)

function renameCtxDelete() {
  const i = newNames.value.indexOf(renameCtx.value.name)
  if (i !== -1) deleteOne(i)
  closeRenameCtx()
}

const emit = defineEmits(['scroll'])

let _scrollRaf = null
function onScroll(e) {
  if (_scrollRaf) return
  _scrollRaf = requestAnimationFrame(() => {
    emit('scroll', e.target.scrollTop)
    _scrollRaf = null
  })
}

defineExpose({ rightListRef })

// Live episode coherence check
const paired = computed(pairedNames)
// The file a name is for can be on another row of the other column: then it is said.
const isElsewhere = i => paired.value[i].path && paired.value[i].path !== filtered.value[i]?.path
const liveEpCheck = computed(() => {
  return paired.value.map(n => {
    const { season, episode: srcEp } = episodeOf(n.oldName)
    const srcSeason = season ?? seasonOfFolder(n.path)
    const { season: propSeason, episode: propEp } = numbersInName(n.name)
    if (srcEp === null || propEp === null) return null
    return {
      epMismatch: srcEp !== propEp,
      seasonMismatch: srcSeason !== null && propSeason !== null && srcSeason !== propSeason,
      srcEp,
      propEp,
      srcSeason,
      propSeason,
    }
  })
})
</script>

<style scoped>
.mm-new-row.selected {
  background: rgb(var(--accent-rgb), 0.12);
  outline: 1px solid var(--accent-500);
  outline-offset: -1px;
}
.mm-file-list:focus {
  outline: none;
}
/* The new name first: the file it comes from takes what is left of the row. */
.mm-new-name {
  flex-basis: auto;
}
.mm-new-from {
  flex: 0 1000 auto;
  min-width: 3ch;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-muted);
  font-size: var(--text-2xs);
}
</style>
