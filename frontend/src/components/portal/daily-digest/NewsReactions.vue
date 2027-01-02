<template>
  <!-- Over: what is left to read is how many there were. -->
  <ul v-if="over" class="nre" :aria-label="$t('portal.news.reactions.title')">
    <li v-for="one in left" :key="one" class="nre-pill" :class="{ 'nre-pill--mine': isMine(one) }">
      <span aria-hidden="true">{{ NEWS_REACTION_SMILEY[one] }}</span>
      <span class="nre-count" aria-hidden="true">{{ localizedNumber(countOf(one)) }}</span>
      <span class="sr-only">{{ labelOf(one) }}</span>
    </li>
  </ul>
  <div v-else class="nre" role="group" :aria-label="$t('portal.news.reactions.react')">
    <button
      v-for="one in SMILEYS"
      :key="one"
      type="button"
      class="nre-pill nre-pill--button"
      :class="{ 'nre-pill--mine': isMine(one) }"
      :aria-pressed="isMine(one) ? 'true' : 'false'"
      :aria-disabled="reactions.busy ? 'true' : null"
      :aria-label="labelOf(one)"
      :title="$t(`portal.news.reactions.names.${one}`)"
      @click="$emit('react', isMine(one) ? null : one)"
    >
      <span aria-hidden="true">{{ NEWS_REACTION_SMILEY[one] }}</span>
      <span v-if="countOf(one)" class="nre-count" aria-hidden="true">
        {{ localizedNumber(countOf(one)) }}
      </span>
    </button>
    <!-- Always there: a region that appears with its text is not read out. -->
    <span class="sr-only" role="status">{{ told }}</span>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { NEWS_REACTION_SMILEY } from '@/constants/newsActivity'
import { localizedNumber } from '@/utils/localizedNumber'

const SMILEYS = Object.keys(NEWS_REACTION_SMILEY)

const props = defineProps({
  /** How many of each (`counts`), the one of the reader (`mine`), and whether theirs is on its way (`busy`). */
  reactions: { type: Object, required: true },
  over: { type: Boolean, default: false },
})
// The smiley to leave, or null to take it back.
defineEmits(['react'])

const { t } = useI18n()
const told = ref('')

const countOf = one => props.reactions.counts[one] ?? 0
const isMine = one => props.reactions.mine === one
const left = computed(() => SMILEYS.filter(countOf))

function labelOf(one) {
  const n = countOf(one)
  const name = t(`portal.news.reactions.names.${one}`)
  return t('portal.news.reactions.count', { name, n: localizedNumber(n) }, n)
}

// The colour of a button says it to the others.
watch(
  () => props.reactions.mine,
  mine => {
    told.value = mine
      ? t('portal.news.reactions.saved', { name: t(`portal.news.reactions.names.${mine}`) })
      : t('portal.news.reactions.removed')
  },
)
</script>

<style scoped>
.nre {
  position: relative; /* holds its sr-only text */
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-1);
}
.nre-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--portal-space-1);
  box-sizing: border-box;
  padding: var(--portal-space-0-5) var(--portal-space-1-5);
  border: var(--portal-border-width) solid var(--portal-border-subtle);
  border-radius: var(--portal-radius-pill);
  background: var(--portal-surface-2);
  color: var(--portal-text-secondary-solid);
  font: inherit;
  font-size: var(--portal-text-md);
  line-height: 1;
}
.nre-pill--button {
  min-width: var(--portal-touch-target);
  min-height: var(--portal-touch-target);
  cursor: pointer;
  transition:
    background var(--portal-dur-fast) var(--portal-ease-default),
    border-color var(--portal-dur-fast) var(--portal-ease-default);
}
.nre-pill--button:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
.nre-pill--mine {
  border-color: rgb(var(--portal-accent-500-rgb), 0.6);
  background: rgb(var(--portal-accent-500-rgb), 0.24);
  color: var(--portal-accent-200);
}
.nre-count {
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-bold);
  font-variant-numeric: tabular-nums;
}
@media (hover: hover) {
  .nre-pill--button:hover {
    border-color: rgb(var(--portal-accent-500-rgb), 0.6);
  }
}
@media (prefers-reduced-motion: reduce) {
  .nre-pill--button {
    transition: none;
  }
}
</style>
