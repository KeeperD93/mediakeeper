<template>
  <Teleport to="body">
    <div
      v-if="ctxMenu.show"
      class="mm-ctx-menu"
      :style="{ top: ctxMenu.y + 'px', left: ctxMenu.x + 'px' }"
    >
      <button class="mm-ctx-item" @click="$emit('ctx-rename')">
        <Pencil :size="13" />
        {{ $t('mediaManager.ctxRename') }}
      </button>
      <button class="mm-ctx-item" @click="$emit('ctx-move')">
        <ArrowLeftRight :size="13" />
        {{ $t('mediaManager.ctxMove') }}
      </button>
      <button
        v-if="ctxMenu.file?.type === FILE_TYPE.FILE"
        class="mm-ctx-item"
        @click="$emit('ctx-info')"
      >
        <Info :size="13" />
        {{ $t('mediaManager.ctxInfo') }}
      </button>
      <div class="mm-ctx-sep" />
      <button class="mm-ctx-item mm-ctx-danger" @click="$emit('ctx-delete')">
        <Trash2 :size="13" />
        {{ $t('mediaManager.ctxDelete') }}
      </button>
    </div>
    <div v-if="inlineRename.show" class="mm-overlay show" @click.self="$emit('close-rename')">
      <div
        ref="renamePanelRef"
        class="mm-ctx-rename-modal"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="renameTitleId"
      >
        <div class="mm-cat-modal-header">
          <span :id="renameTitleId">{{ $t('mediaManager.ctxRename') }}</span>
          <button
            class="mm-btn-sm mm-close-btn"
            :title="$t('common.close')"
            @click="$emit('close-rename')"
          >
            <X :size="12" />
          </button>
        </div>
        <div class="mm-inline-rename-body">
          <input
            ref="renameInputRef"
            :value="inlineRename.value"
            class="mm-cat-input mm-input-full"
            :aria-labelledby="renameTitleId"
            @input="$emit('update:rename-value', $event.target.value)"
            @keydown.enter="$emit('submit-rename')"
          />
        </div>
        <div class="mm-cat-modal-footer">
          <button class="mm-btn-sm" @click="$emit('close-rename')">
            {{ $t('common.cancel') }}
          </button>
          <button
            class="mm-btn-sm mm-btn-accent"
            :disabled="!inlineRename.value.trim()"
            @click="$emit('submit-rename')"
          >
            <Check :size="12" />
            {{ $t('mediaManager.ctxRename') }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { ArrowLeftRight, Check, Info, Pencil, Trash2, X } from 'lucide-vue-next'
import { FILE_TYPE } from '@/constants/mediaManager'

const props = defineProps({
  ctxMenu: { type: Object, required: true },
  inlineRename: { type: Object, required: true },
})
const emit = defineEmits([
  'ctx-rename',
  'ctx-move',
  'ctx-info',
  'ctx-delete',
  'submit-rename',
  'close-rename',
  'update:rename-value',
])

const renamePanelRef = ref(null)
const renameInputRef = ref(null)
const renameTitleId = useId()
const renameOpen = computed(() => props.inlineRename.show)
useFocusTrap({
  active: renameOpen,
  containerRef: renamePanelRef,
  initialFocusRef: renameInputRef,
  onEscape: () => emit('close-rename'),
})
watch(renameOpen, async open => {
  if (!open) return
  await nextTick()
  renameInputRef.value.select()
})
</script>

<style scoped>
.mm-close-btn {
  padding: 3px 8px;
}
.mm-inline-rename-body {
  padding: 0.8rem 1rem;
}
.mm-input-full {
  width: 100%;
}
</style>
