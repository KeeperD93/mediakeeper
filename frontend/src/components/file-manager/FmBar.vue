<template>
  <div v-if="hasLines" class="fm-bar">
    <label class="fm-filter">
      <Search :size="15" aria-hidden="true" />
      <input
        ref="input"
        v-model="filter"
        type="search"
        :placeholder="$t('fileManager.bar.filter')"
        :aria-label="$t('fileManager.bar.filter')"
        @keydown.esc.stop="filter = ''"
        @keydown.down.prevent="emit('go')"
      />
    </label>
    <div class="fm-orders" role="group" :aria-label="$t('fileManager.bar.order')">
      <button
        v-for="by in SORT"
        :key="by"
        type="button"
        class="fm-order"
        :class="{ on: sort.by === by }"
        :aria-pressed="sort.by === by"
        @click="sortBy(by)"
      >
        {{ $t(`fileManager.bar.by.${by}`) }}
        <component
          :is="sort.isReversed ? ArrowUp : ArrowDown"
          v-if="sort.by === by"
          :size="13"
          aria-hidden="true"
        />
        <span v-if="sort.by === by && sort.isReversed" class="sr-only">
          {{ $t('fileManager.bar.reversed') }}
        </span>
      </button>
    </div>
    <MkButton
      v-if="settled.size"
      variant="ghost"
      size="sm"
      class="fm-to-change"
      :aria-pressed="hidesSettled"
      @click="hidesSettled = !hidesSettled"
    >
      {{ $t('fileManager.bar.toChange', { n: nToChange }, nToChange) }}
    </MkButton>
    <MkButton variant="ghost" size="sm" aria-keyshortcuts="Control+A" @click="tickAll">
      {{ $t(isAllTicked ? 'fileManager.bar.untickAll' : 'fileManager.bar.tickAll') }}
    </MkButton>
    <span v-if="tickedLines.length" role="status" class="fm-ticked">
      {{ $t('fileManager.bar.ticked', { n: tickedLines.length }, tickedLines.length) }}
    </span>
    <button
      v-if="notShown"
      type="button"
      class="fm-others"
      :aria-expanded="showsOthers"
      @click="showsOthers = !showsOthers"
    >
      {{
        showsOthers
          ? $t('fileManager.bar.hideOthers')
          : $t('fileManager.bar.showOthers', { n: notShown }, notShown)
      }}
    </button>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ArrowDown, ArrowUp, Search } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { NAME_STATE, SORT } from '@/constants/fileManager'

const { listing, lines, filter, sort, sortBy, tickedLines, tickAll, showsOthers } = useFileManager()
const { named, settled, hidesSettled } = useFileManager()
const emit = defineEmits(['go'])
const input = ref(null)

const notShown = computed(() => listing.value.others.length + listing.value.unnamed)
const hasLines = computed(() => listing.value.items.length > 0 || notShown.value > 0)
// Those whose name was looked for: nothing says yet that the others are to change.
const nToChange = computed(
  () =>
    [...named.value].filter(
      ([path, { state }]) => state !== NAME_STATE.WAITING && !settled.value.has(path),
    ).length,
)
const isAllTicked = computed(
  () => lines.value.length > 0 && tickedLines.value.length === lines.value.length,
)

defineExpose({ focusFilter: () => input.value?.focus() })
</script>

<style scoped>
.fm-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
}

.fm-filter {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 240px;
  height: 32px;
  padding: 0 var(--space-3);
  color: var(--text-muted);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-btn);
}

.fm-to-change[aria-pressed='true'] {
  color: var(--text-primary);
  border-color: var(--accent-400);
}

.fm-filter:focus-within {
  border-color: var(--accent-400);
}

.fm-filter input {
  flex: 1;
  min-width: 0;
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: none;
  border: 0;
  outline: none;
}

.fm-orders {
  display: flex;
  gap: var(--space-half);
  padding: var(--space-half);
  background: var(--surface-2);
  border-radius: var(--radius-btn);
}

.fm-order {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  height: 28px;
  padding: 0 var(--space-3);
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-weight: var(--font-medium);
  background: none;
  border: 0;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.fm-order.on {
  color: var(--text-primary);
  background: var(--surface-3);
}

.fm-ticked {
  color: var(--text-primary);
}

.fm-others {
  margin-left: auto;
  color: var(--text-muted);
  font-size: var(--text-xs);
  text-decoration: underline;
  background: none;
  border: 0;
  cursor: pointer;
}

.fm-order:focus-visible,
.fm-others:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
