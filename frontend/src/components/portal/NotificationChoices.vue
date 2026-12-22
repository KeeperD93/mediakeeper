<template>
  <p v-if="loading" class="nch-note" role="status">{{ $t('common.loading') }}</p>
  <p v-else-if="failed" class="nch-note" role="alert">
    {{ $t('portal.notificationChoices.loadFailed') }}
    <button type="button" class="nch-retry" @click="load">{{ $t('common.retry') }}</button>
  </p>
  <ul v-else class="nch">
    <li v-for="family in families" :key="family.key" class="nch-family">
      <component :is="`h${level}`" class="nch-head">
        <button
          type="button"
          class="nch-toggle"
          :aria-expanded="opened.has(family.key) ? 'true' : 'false'"
          :aria-controls="`${uid}-${family.key}`"
          @click="toggle(family.key)"
        >
          <span class="nch-name">
            {{ $t(`portal.notificationChoices.families.${family.key}`) }}
          </span>
          <span class="nch-state">{{ stateOf(family) }}</span>
          <ChevronDown class="nch-chevron" :size="16" aria-hidden="true" />
        </button>
      </component>
      <ul v-show="opened.has(family.key)" :id="`${uid}-${family.key}`" class="nch-lines">
        <li v-for="line in family.situations" :key="line.kind">
          <label class="nch-line" :class="{ 'is-locked': line.mandatory }">
            <input
              class="nch-box"
              type="checkbox"
              :checked="line.enabled"
              :disabled="line.mandatory"
              @change="choose(line, $event.target.checked)"
            />
            <span class="nch-text">
              {{ $t(`portal.notificationChoices.situations.${line.kind}`) }}
            </span>
            <span v-if="line.mandatory" class="nch-always">
              <Lock :size="12" aria-hidden="true" />
              {{ $t('portal.notificationChoices.always') }}
            </span>
          </label>
        </li>
      </ul>
    </li>
  </ul>
</template>

<script setup>
// The one list of what tells a member, in the settings and in the first-login wizard:
// each family folded with its state, each situation a box, some of them locked on.
import { onMounted, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown, Lock } from 'lucide-vue-next'
import { useNotificationChoices } from '@/composables/portal/useNotificationChoices'

defineProps({
  // Heading level of the families, one under the title the list sits below.
  level: { type: Number, required: true },
})

const { t } = useI18n()
const { families, loading, failed, load, choose } = useNotificationChoices()
const uid = useId()
const opened = ref(new Set())

function toggle(key) {
  if (!opened.value.delete(key)) opened.value.add(key)
}

function stateOf({ situations }) {
  const on = situations.filter(line => line.enabled).length
  return on === situations.length
    ? t('portal.notificationChoices.allOn')
    : t('portal.notificationChoices.someOn', { n: on, total: situations.length })
}

onMounted(load)
</script>

<style scoped>
.nch,
.nch-lines {
  margin: 0;
  padding: 0;
  list-style: none;
}
.nch {
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-lg);
  background: var(--portal-surface-1);
}
.nch-family + .nch-family {
  border-top: var(--portal-border-width) solid var(--portal-border-subtle);
}
.nch-head {
  margin: 0;
  font: inherit;
}
.nch-toggle {
  display: flex;
  align-items: center;
  gap: var(--portal-space-3);
  width: 100%;
  min-height: var(--portal-touch-target);
  padding: var(--portal-space-2-5) var(--portal-space-4);
  border: none;
  border-radius: var(--portal-radius-lg);
  background: transparent;
  color: var(--portal-text-primary);
  font: inherit;
  font-size: var(--portal-text-base);
  text-align: left;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.nch-name {
  flex: 1;
  min-width: 0;
  font-weight: var(--portal-font-medium);
}
.nch-state {
  flex: none;
  color: var(--portal-text-secondary);
  font-size: var(--portal-text-xs);
}
.nch-chevron {
  flex: none;
  color: var(--portal-text-secondary);
  transition: transform var(--portal-dur-base) var(--portal-ease-default);
}
.nch-toggle[aria-expanded='true'] .nch-chevron {
  transform: rotate(180deg);
}
.nch-lines {
  padding: 0 var(--portal-space-2) var(--portal-space-2);
}
.nch-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--portal-space-1) var(--portal-space-3);
  min-height: var(--portal-touch-target);
  padding: var(--portal-space-1-5) var(--portal-space-2);
  border-radius: var(--portal-radius-md);
  color: var(--portal-text-body);
  font-size: var(--portal-text-sm);
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.nch-line.is-locked {
  cursor: default;
}
.nch-box {
  flex: none;
  width: var(--portal-checkbox-size);
  height: var(--portal-checkbox-size);
  margin: 0;
  accent-color: var(--portal-accent-500);
  cursor: inherit;
}
.nch-text {
  flex: 1;
  min-width: 0;
}
.nch-always {
  display: inline-flex;
  align-items: center;
  gap: var(--portal-space-1);
  color: var(--portal-text-secondary);
  font-size: var(--portal-text-xs);
}
.nch-note {
  margin: 0;
  color: var(--portal-text-secondary);
  font-size: var(--portal-text-sm);
}
.nch-retry {
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-2);
  border: none;
  background: transparent;
  color: var(--portal-accent-light);
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}
.nch :is(button, input):focus-visible,
.nch-retry:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
@media (hover: hover) {
  .nch-line:not(.is-locked):hover {
    background: var(--portal-surface-2);
  }
}
@media (prefers-reduced-motion: reduce) {
  .nch-chevron {
    transition: none;
  }
}
</style>
