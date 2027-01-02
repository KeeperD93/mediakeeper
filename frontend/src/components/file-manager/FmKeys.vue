<template>
  <FmWindow :title="$t('fileManager.keys.title')" @close="emit('close')">
    <dl class="fm-keys">
      <template v-for="one in KEYS" :key="one">
        <dt>
          <kbd>{{ $t(`fileManager.keys.${one}.key`) }}</kbd>
        </dt>
        <dd>{{ $t(`fileManager.keys.${one}.does`) }}</dd>
      </template>
    </dl>
    <template #actions>
      <MkButton @click="emit('close')">{{ $t('common.close') }}</MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import MkButton from '@/components/common/MkButton.vue'
import FmWindow from './FmWindow.vue'

const KEYS = [
  'lines',
  'open',
  'climb',
  'beside',
  'tick',
  'range',
  'all',
  'name',
  'info',
  'cut',
  'paste',
  'undo',
  'remove',
  'filter',
  'reload',
]
const emit = defineEmits(['close'])
</script>

<style scoped>
.fm-keys {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: var(--space-2) var(--space-4);
  align-items: center;
  margin: 0;
}

.fm-keys dt {
  text-align: right;
}

.fm-keys dd {
  margin: 0;
}

.fm-keys kbd {
  padding: var(--space-1) var(--space-2);
  color: var(--text-primary);
  font-size: var(--text-xs);
  background: var(--surface-3);
  border-radius: var(--radius-sm);
}
</style>
