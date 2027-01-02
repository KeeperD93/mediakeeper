<template>
  <!-- Over: a figure to read, no longer a button. -->
  <span v-if="over" class="nsm-pill" :class="{ 'nsm-pill--mine': isMine }">
    <span aria-hidden="true">{{ NEWS_REACTION_SMILEY[smiley] }}</span>
    <span class="nsm-count" aria-hidden="true">{{ localizedNumber(n) }}</span>
    <span class="sr-only">{{ label }}</span>
  </span>
  <button
    v-else
    type="button"
    class="nsm"
    :data-smiley="smiley"
    :aria-pressed="isMine ? 'true' : 'false'"
    :aria-disabled="reactions.busy ? 'true' : null"
    :aria-label="label"
    :title="name"
  >
    <span class="nsm-pill" :class="{ 'nsm-pill--mine': isMine }" aria-hidden="true">
      <span>{{ NEWS_REACTION_SMILEY[smiley] }}</span>
      <span v-if="n" class="nsm-count">{{ localizedNumber(n) }}</span>
    </span>
  </button>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { NEWS_REACTION_SMILEY } from '@/constants/newsActivity'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  /** One of `NEWS_REACTION_SMILEY`. */
  smiley: { type: String, required: true },
  /** Those of the item, as `NewsReactions.vue` gets them. */
  reactions: { type: Object, required: true },
  over: { type: Boolean, default: false },
})

const { t } = useI18n()
const n = computed(() => props.reactions.counts[props.smiley] ?? 0)
const isMine = computed(() => props.reactions.mine === props.smiley)
const name = computed(() => t(`portal.news.reactions.names.${props.smiley}`))
const label = computed(() =>
  t('portal.news.reactions.count', { name: name.value, n: localizedNumber(n.value) }, n.value),
)
</script>

<style scoped>
/* As tall as a thumb needs, around a pill that looks smaller. */
.nsm {
  display: inline-flex;
  align-items: center;
  min-width: var(--portal-touch-target);
  min-height: var(--portal-touch-target);
  padding: 0;
  border: none;
  border-radius: var(--portal-radius-pill);
  background: none;
  font: inherit;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.nsm-pill {
  position: relative; /* holds its sr-only text */
  display: inline-flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: var(--portal-space-1);
  box-sizing: border-box;
  padding: var(--portal-space-0-5) var(--portal-space-1-5);
  border: var(--portal-border-width) solid var(--portal-border-subtle);
  border-radius: var(--portal-radius-pill);
  background: var(--portal-surface-2);
  color: var(--portal-text-secondary-solid);
  font-size: var(--portal-text-md);
  line-height: 1;
  transition:
    background var(--portal-dur-fast) var(--portal-ease-default),
    border-color var(--portal-dur-fast) var(--portal-ease-default);
}
.nsm .nsm-pill {
  min-height: var(--portal-space-8);
  padding-inline: var(--portal-space-2);
}
.nsm:focus-visible {
  outline: none;
}
.nsm:focus-visible .nsm-pill {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
.nsm-pill--mine {
  border-color: rgb(var(--portal-accent-500-rgb), 0.6);
  background: rgb(var(--portal-accent-500-rgb), 0.24);
  color: var(--portal-accent-200);
}
.nsm-count {
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-bold);
  font-variant-numeric: tabular-nums;
}
@media (hover: hover) {
  .nsm:hover .nsm-pill {
    border-color: rgb(var(--portal-accent-500-rgb), 0.6);
  }
}
@media (prefers-reduced-motion: reduce) {
  .nsm-pill {
    transition: none;
  }
}
</style>
