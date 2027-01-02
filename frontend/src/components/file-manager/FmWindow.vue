<template>
  <Teleport to="body">
    <div class="fm-veil">
      <section
        ref="panel"
        class="fm-window"
        :class="{ 'fm-window--wide': isWide }"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        tabindex="-1"
      >
        <header class="fm-window-head">
          <h2 :id="titleId">{{ title }}</h2>
          <MkButton
            variant="icon"
            size="sm"
            icon="x"
            :aria-label="$t('common.close')"
            @click="emit('close')"
          />
        </header>
        <div class="fm-window-body"><slot /></div>
        <footer v-if="$slots.actions" class="fm-window-actions"><slot name="actions" /></footer>
      </section>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import { useFocusTrap } from '@/composables/useFocusTrap'

/** A window of the media manager. A click beside it does not close it: something may be written there. */
defineProps({
  title: { type: String, required: true },
  isWide: { type: Boolean, default: false },
})
const emit = defineEmits(['close'])
const titleId = useId()
const panel = ref(null)
// The field the window was opened to write in, when it has one.
const first = computed(() => panel.value?.querySelector('[data-first]') ?? panel.value)
useFocusTrap({
  active: ref(true),
  containerRef: panel,
  initialFocusRef: first,
  onEscape: () => emit('close'),
})
</script>

<style scoped>
.fm-veil {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: grid;
  place-items: center;
  padding: var(--space-4);
  background: var(--overlay-backdrop);
}

.fm-window {
  display: flex;
  flex-direction: column;
  width: min(560px, 100%);
  max-height: 86vh;
  color: var(--text-secondary);
  font-size: var(--text-sm);
  background: var(--overlay-bg);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-modal);
  backdrop-filter: var(--blur-md);
}

.fm-window--wide {
  width: min(960px, 100%);
}

.fm-window-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
}

.fm-window-head h2 {
  margin: 0;
  color: var(--text-primary);
  font-size: var(--text-md);
  font-weight: var(--font-bold);
}

.fm-window-body {
  min-height: 0;
  padding: 0 var(--space-5);
  overflow-y: auto;
}

.fm-window-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5);
}
</style>
