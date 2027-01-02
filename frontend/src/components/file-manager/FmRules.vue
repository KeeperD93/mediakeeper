<template>
  <fieldset class="fm-rules">
    <legend>{{ $t('fileManager.rules.title') }}</legend>
    <p class="fm-rules-hint">{{ $t('fileManager.rules.hint') }}</p>
    <ul class="fm-rules-list">
      <li v-for="(rule, i) in rules" :key="i" class="fm-rule">
        <input v-model="rule.is_on" type="checkbox" :aria-label="$t('fileManager.rules.on')" />
        <input
          v-model="rule.find"
          class="fm-rule-text"
          maxlength="120"
          :aria-label="$t('fileManager.names.find')"
          :placeholder="$t('fileManager.names.find')"
        />
        <ArrowRight :size="15" aria-hidden="true" />
        <input
          v-model="rule.replace"
          class="fm-rule-text"
          maxlength="120"
          :aria-label="$t('fileManager.names.by')"
          :placeholder="$t('fileManager.rules.nothing')"
        />
        <label class="fm-rule-kind" :title="$t('fileManager.rules.expressionHint')">
          <input v-model="rule.is_expression" type="checkbox" />
          {{ $t('fileManager.rules.expression') }}
        </label>
        <MkButton
          variant="icon"
          size="sm"
          icon="trash-2"
          :aria-label="$t('fileManager.rules.remove')"
          @click="rules.splice(i, 1)"
        />
      </li>
    </ul>
    <MkButton variant="ghost" size="sm" icon="plus" class="fm-rules-add" @click="add">
      {{ $t('fileManager.rules.add') }}
    </MkButton>
  </fieldset>
</template>

<script setup>
import { ArrowRight } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'

const rules = defineModel({ type: Array, required: true })
const add = () => rules.value.push({ find: '', replace: '', is_expression: false, is_on: true })
</script>

<style scoped>
.fm-rules,
.fm-rules-list {
  grid-template-columns: minmax(0, 1fr);
}

.fm-rules {
  display: grid;
  gap: var(--space-2);
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}

.fm-rules legend {
  color: var(--text-primary);
  font-weight: var(--font-bold);
}

.fm-rules-hint {
  margin: 0;
  color: var(--text-muted);
}

.fm-rules-list {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.fm-rule {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.fm-rule-text {
  flex: 1;
  min-width: 0;
  height: 32px;
  padding: 0 var(--space-3);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-rule-kind {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.fm-rules-add {
  justify-self: start;
}

.fm-rule-text:focus-visible {
  outline: var(--focus-ring);
  outline-offset: -2px;
}
</style>
