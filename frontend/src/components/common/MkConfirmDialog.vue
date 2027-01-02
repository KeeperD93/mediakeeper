<template>
  <Teleport to="body">
    <div
      v-if="state.open"
      class="mk-modal-sheet mk-confirm-overlay"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="said.title ? 'mk-confirm-title' : null"
      @click.self="cancel"
    >
      <div ref="panelRef" class="mk-modal-sheet-panel mk-confirm-panel">
        <h2 v-if="said.title" id="mk-confirm-title" class="mk-confirm-title">
          {{ said.title }}
        </h2>
        <p v-if="said.message" class="mk-confirm-message">
          {{ said.message }}
        </p>

        <ul v-if="said.items.length" class="mk-confirm-items" tabindex="0">
          <li v-for="(line, i) in said.items" :key="i">{{ line }}</li>
        </ul>

        <div v-if="state.detail" class="mk-confirm-detail" role="status">
          <MkSpinner v-if="state.pending" size="sm" inline aria-hidden="true" />
          {{ state.detail }}
        </div>

        <label v-if="state.option" class="mk-confirm-option">
          <input
            type="checkbox"
            :checked="state.optionChecked"
            @change="tick($event.target.checked)"
          />
          {{ state.option }}
        </label>

        <div class="mk-confirm-actions">
          <button
            ref="cancelBtn"
            type="button"
            class="mk-confirm-btn mk-confirm-btn-cancel"
            @click="cancel"
          >
            {{ cancelLabel }}
          </button>
          <button
            type="button"
            class="mk-confirm-btn mk-confirm-btn-confirm"
            :class="'mk-confirm-btn-' + state.variant"
            :disabled="state.pending"
            @click="accept"
          >
            {{ confirmLabel }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { QUEUED_PROMPT_GUARD_MS, _useConfirmState } from '@/composables/useConfirm'
import { useFocusTrap } from '@/composables/useFocusTrap'
import MkSpinner from './MkSpinner.vue'

const { t } = useI18n()
const { state, accept: say, cancel, tick } = _useConfirmState()

// A question asked by the answer to the one before takes its place under the mouse: the
// second click of a double click was not meant for it. One asked by another click or key was.
let closedAt = -Infinity
let acceptableFrom = 0
const forgetAnswer = () => (closedAt = -Infinity)
const GESTURES = ['click', 'keydown']
onMounted(() => GESTURES.forEach(one => window.addEventListener(one, forgetAnswer, true)))
onUnmounted(() => GESTURES.forEach(one => window.removeEventListener(one, forgetAnswer, true)))
watch(
  () => state.value.open,
  open => {
    if (open) acceptableFrom = closedAt + QUEUED_PROMPT_GUARD_MS
    else closedAt = Date.now()
  },
  { flush: 'sync' },
)
function accept() {
  if (Date.now() >= acceptableFrom) say()
}

const panelRef = ref(null)
const cancelBtn = ref(null)

// What the question says, the box under it taken into account.
const said = computed(() =>
  state.value.optionChecked ? { ...state.value, ...state.value.ticked } : state.value,
)
const confirmLabel = computed(() => said.value.confirmLabel || t('common.confirm'))
const cancelLabel = computed(() => state.value.cancelLabel || t('common.cancel'))

function onKey(e) {
  if (!state.value.open || e.key !== 'Enter') return
  // A held key repeats: it never answers a prompt (a queued one included).
  if (e.repeat) {
    e.preventDefault()
    return
  }
  // A focused dialog button answers for itself: Enter on Cancel cancels.
  if (e.target instanceof HTMLButtonElement && e.target.closest('.mk-confirm-panel')) return
  e.preventDefault()
  accept()
}

watch(
  () => state.value.open,
  v => {
    if (v) window.addEventListener('keydown', onKey)
    else window.removeEventListener('keydown', onKey)
  },
)

useFocusTrap({
  active: computed(() => state.value.open),
  containerRef: panelRef,
  initialFocusRef: cancelBtn,
  onEscape: cancel,
})
</script>

<style scoped>
.mk-confirm-overlay {
  z-index: 10000;
}

.mk-confirm-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--border-default);
  padding: 24px 20px calc(20px + env(safe-area-inset-bottom, 0px));
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.mk-confirm-title {
  font-size: var(--text-lg);
  font-weight: var(--font-bold);
  color: var(--text-primary);
  margin: 0;
  line-height: 1.3;
}

.mk-confirm-message {
  font-size: var(--text-sm);
  color: var(--text-muted);
  margin: 0;
  line-height: 1.5;
}

.mk-confirm-option {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  cursor: pointer;
}
.mk-confirm-option input {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  accent-color: var(--accent-500);
}

.mk-confirm-items {
  max-height: 40vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
  font-size: var(--text-xs);
  color: var(--text-secondary);
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.mk-confirm-detail {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--text-primary);
  line-height: 1.5;
}

.mk-confirm-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  justify-content: flex-end;
  flex-wrap: wrap;
}

.mk-confirm-btn {
  padding: 9px 16px;
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  border-radius: var(--radius-btn);
  border: 1px solid transparent;
  cursor: pointer;
  font-family: inherit;
  transition:
    background var(--duration-base),
    color var(--duration-base),
    border-color var(--duration-base);
  min-width: 96px;
}
.mk-confirm-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.mk-confirm-btn-cancel {
  background: transparent;
  color: var(--text-muted);
  border-color: var(--border-default);
}
@media (hover: hover) {
  .mk-confirm-btn-cancel:hover {
    color: var(--text-primary);
    border-color: var(--border-strong);
  }
}

.mk-confirm-btn-info {
  background: rgb(var(--accent-rgb), 0.15);
  color: var(--accent-300);
  border-color: rgb(var(--accent-rgb), 0.25);
}
@media (hover: hover) {
  .mk-confirm-btn-info:hover {
    background: rgb(var(--accent-rgb), 0.25);
  }
}

.mk-confirm-btn-warn {
  background: rgb(var(--color-warning-rgb), 0.15);
  color: var(--color-warning);
  border-color: rgb(var(--color-warning-rgb), 0.3);
}
@media (hover: hover) {
  .mk-confirm-btn-warn:hover {
    background: rgb(var(--color-warning-rgb), 0.25);
  }
}

.mk-confirm-btn-danger {
  background: rgb(var(--color-error-rgb), 0.15);
  color: var(--color-error);
  border-color: rgb(var(--color-error-rgb), 0.3);
}
@media (hover: hover) {
  .mk-confirm-btn-danger:hover {
    background: rgb(var(--color-error-rgb), 0.25);
  }
}

@media (min-width: 768px) {
  .mk-confirm-panel {
    padding: 24px;
  }
}
</style>
