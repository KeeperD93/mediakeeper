<template>
  <div class="fm-tools">
    <label class="fm-tool">
      {{ $t('fileManager.tools.language') }}
      <select v-model="language" class="fm-tool-select mk-select-chevron">
        <option value="">{{ $t('fileManager.tools.pageLanguage') }}</option>
        <option v-for="one in TMDB_LANGS" :key="one.code" :value="one.code">
          {{ $t(`fileManager.tools.languages.${one.code}`) }}
        </option>
      </select>
    </label>
    <label class="fm-tool">
      <input v-model="hasThreeDigits" type="checkbox" />
      {{ $t('fileManager.tools.threeDigits') }}
    </label>
    <label class="fm-tool">
      <input v-model="wanted.spaces" type="checkbox" />
      {{ $t('fileManager.tools.spaces') }}
    </label>
    <label class="fm-tool">
      <input v-model="showsChanges" type="checkbox" />
      {{ $t('fileManager.tools.changes') }}
    </label>
    <div class="fm-cases" role="group" :aria-label="$t('fileManager.tools.case')">
      <button
        v-for="one in CASES"
        :key="one"
        type="button"
        class="fm-case"
        :class="{ on: wanted.case === one }"
        :aria-pressed="wanted.case === one"
        @click="wanted.case = wanted.case === one ? NAME_CASE.AS_IS : one"
      >
        {{ $t(`fileManager.tools.cases.${one}`) }}
      </button>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { NAME_CASE } from '@/constants/fileManager'
import { TMDB_LANGS } from '@/constants/tmdbLangs'

const CASES = [NAME_CASE.TITLE, NAME_CASE.UPPER, NAME_CASE.LOWER]
const { wanted, naming, saveNaming, showsChanges } = useFileManager()

const language = computed({
  get: () => naming.value?.language ?? '',
  set: value => saveNaming({ language: value }),
})
const hasThreeDigits = computed({
  get: () => naming.value?.digits === 3,
  set: value => saveNaming({ digits: value ? 3 : 2 }),
})
</script>

<style scoped>
.fm-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3) var(--space-5);
  padding-top: var(--space-3);
  border-top: 1px solid var(--border-default);
}

.fm-tool {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  cursor: pointer;
}

.fm-tool-select {
  height: 30px;
  padding-left: 12px;
  color: var(--text-primary);
  font-size: var(--text-xs);
  background-color: var(--bg-tertiary);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-cases {
  display: flex;
  gap: var(--space-1);
}

.fm-case {
  height: 28px;
  padding: 0 var(--space-3);
  color: var(--text-muted);
  font-size: var(--text-xs);
  background: var(--surface-3);
  border: 1px solid transparent;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

.fm-case.on {
  color: var(--text-primary);
  border-color: var(--accent-400);
}

.fm-case:focus-visible,
.fm-tool-select:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
