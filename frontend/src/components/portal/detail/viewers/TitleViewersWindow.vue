<template>
  <Teleport to="body">
    <div class="tvw mk-modal-sheet" @click.self="$emit('close')">
      <div
        ref="panelRef"
        class="tvw-panel mk-modal-sheet-panel"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
      >
        <header class="tvw-head">
          <div class="tvw-heading">
            <h2 :id="titleId" class="tvw-title">{{ $t('portal.detail.viewers.title') }}</h2>
            <p class="tvw-media">{{ media.title }}</p>
          </div>
          <button
            ref="closeRef"
            type="button"
            class="tvw-close"
            :aria-label="$t('common.close')"
            @click="$emit('close')"
          >
            <X :size="18" aria-hidden="true" />
          </button>
        </header>

        <p v-if="loading" class="tvw-state" role="status">{{ $t('common.loading') }}</p>
        <div v-else-if="failed" class="tvw-state">
          <p role="alert">{{ $t('portal.detail.viewers.error') }}</p>
          <button type="button" class="tvw-retry" @click="retry">{{ $t('common.retry') }}</button>
        </div>
        <p v-else-if="!viewers.length" class="tvw-state">
          {{ $t('portal.detail.viewers.empty') }}
        </p>
        <!-- Focusable: nothing inside is, and the keyboard has to scroll it. -->
        <div v-else class="tvw-body" tabindex="0" role="group" :aria-labelledby="titleId">
          <p class="tvw-legend">
            {{ $t(`portal.detail.viewers.legend.${isTv(media) ? 'tv' : 'movie'}`) }}
          </p>
          <ul class="tvw-list">
            <TitleViewerRow
              v-for="viewer in viewers"
              :key="viewer.user_id"
              :viewer="viewer"
              :episodes-available="episodesAvailable"
            />
          </ul>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, useId } from 'vue'
import { X } from 'lucide-vue-next'
import TitleViewerRow from '@/components/portal/detail/viewers/TitleViewerRow.vue'
import { useBodyScrollLock } from '@/composables/useBodyScrollLock'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { isTv } from '@/constants/media'

defineProps({
  media: { type: Object, required: true },
  viewers: { type: Array, required: true },
  episodesAvailable: { type: Number, default: null },
  loading: { type: Boolean, default: false },
  failed: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'retry'])

const titleId = useId()
const panelRef = ref(null)
const closeRef = ref(null)
const active = ref(true)

useBodyScrollLock(active)
useFocusTrap({
  active,
  containerRef: panelRef,
  initialFocusRef: closeRef,
  onEscape: () => emit('close'),
})

// The button goes while it loads: the focus must stay inside the window.
function retry() {
  closeRef.value.focus()
  emit('retry')
}
</script>

<style scoped>
.tvw {
  z-index: var(--portal-z-modal);
  background: var(--portal-overlay-modal);
}
.tvw-panel {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-radius: var(--portal-radius-lg) var(--portal-radius-lg) 0 0;
  background: var(--portal-panel-bg-dark);
  box-shadow: var(--portal-shadow-popup);
  color: var(--portal-text-body);
}
.tvw-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--portal-space-3);
  padding: var(--portal-space-3) var(--portal-space-4);
  border-bottom: var(--portal-border-width) solid var(--portal-border-default);
}
.tvw-heading {
  min-width: 0;
}
.tvw-title {
  margin: 0;
  font-size: var(--portal-text-lg);
  font-weight: var(--portal-font-extrabold);
  color: var(--portal-text-primary);
}
.tvw-media {
  margin: var(--portal-space-0-5) 0 0;
  font-size: var(--portal-text-sm);
  color: var(--portal-text-body-muted);
  overflow-wrap: anywhere;
}
.tvw-close,
.tvw-retry {
  min-width: var(--portal-touch-target);
  min-height: var(--portal-touch-target);
  border: none;
  border-radius: var(--portal-radius-btn);
  background: var(--portal-surface-4);
  color: var(--portal-text-primary);
  font: inherit;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.tvw-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.tvw-retry {
  margin-top: var(--portal-space-3);
  padding: 0 var(--portal-space-4);
  font-size: var(--portal-text-sm);
}
@media (hover: hover) {
  .tvw-close:hover,
  .tvw-retry:hover {
    background: var(--portal-surface-5);
  }
}
.tvw-close:focus-visible,
.tvw-retry:focus-visible,
.tvw-body:focus-visible {
  outline: var(--portal-focus-ring);
}
.tvw-body:focus-visible {
  outline-offset: calc(-1 * var(--portal-focus-ring-offset));
}
.tvw-state {
  padding: var(--portal-space-8) var(--portal-space-4);
  text-align: center;
  font-size: var(--portal-text-sm);
  color: var(--portal-text-body-muted);
}
.tvw-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: var(--portal-space-3) var(--portal-space-4) var(--portal-space-4);
}
.tvw-legend {
  margin: 0;
  font-size: var(--portal-text-xs);
  line-height: var(--portal-lh-normal);
  color: var(--portal-text-body-muted);
}
.tvw-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
@media (min-width: 768px) {
  .tvw-panel {
    border-radius: var(--portal-radius-lg);
  }
}
</style>
