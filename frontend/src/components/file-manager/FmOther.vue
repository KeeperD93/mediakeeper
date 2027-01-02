<template>
  <FmPane :label="$t('fileManager.duo.second')" @move="emit('move', $event)">
    <nav class="fm-other-tabs" :aria-label="$t('fileManager.places.title')">
      <button
        v-for="place in places"
        :key="place.key"
        type="button"
        class="fm-other-tab"
        :class="{ on: place.key === spot.place?.key, 'fm-other-tab--target': over === place.path }"
        :aria-current="place.key === spot.place?.key || undefined"
        @click="openFolder(place.key)"
        @dragover="overFolder($event, place.path)"
        @drop="dropIn($event, place.path)"
      >
        {{ place.label }}
      </button>
    </nav>
  </FmPane>
</template>

<script setup>
import { createSecondFolder } from '@/composables/file-manager/useFileManager'
import FmPane from './FmPane.vue'

/** The folder beside the first one, to move files from one to the other. */
const emit = defineEmits(['move'])
const { places, spot, openFolder, over, overFolder, dropIn } = createSecondFolder()
</script>

<style scoped>
.fm-other-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.fm-other-tab {
  height: 32px;
  padding: 0 var(--space-3);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  background: none;
  border: 1px solid transparent;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-other-tab:hover {
    color: var(--text-primary);
    background: var(--surface-2);
  }
}

.fm-other-tab.on {
  color: var(--text-primary);
  background: var(--surface-3);
}

.fm-other-tab--target {
  border-color: var(--accent-400);
}

.fm-other-tab:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
