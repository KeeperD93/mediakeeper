<template>
  <li class="ttr">
    <button
      type="button"
      class="ttr-head"
      :aria-expanded="isOpen"
      :aria-controls="panelId"
      @click="isOpen = !isOpen"
    >
      <ChevronRight class="ttr-chevron" :size="16" aria-hidden="true" />
      <span class="ttr-tier">
        {{ $t('portal.admin.debug.tier', { n: trophy.tier }) }}
        <TrophyRarity :rarity="trophy.rarity" />
      </span>
      <span class="ttr-xp">{{ signedNumber(trophy.xp_reward) }} XP</span>
      <span class="ttr-share">
        {{
          $t(
            'portal.admin.debug.holdersShare',
            { n: localizedNumber(trophy.holders), pct: trophy.rarity_pct },
            trophy.holders,
          )
        }}
      </span>
      <TrophyStanding v-if="standing" :standing="standing" :hidden="hidden" class="ttr-standing" />
    </button>

    <div v-if="isOpen" :id="panelId" class="ttr-panel">
      <section>
        <h4 class="ttr-label">{{ $t('portal.admin.debug.howToLabel') }}</h4>
        <MkButton
          v-if="hidden"
          variant="ghost"
          size="sm"
          class="mk-touch-mobile"
          @click="$emit('reveal', trophy.id)"
        >
          {{ $t('portal.admin.debug.reveal') }}
        </MkButton>
        <p v-else ref="textRef" class="ttr-text" tabindex="-1">{{ howTo }}</p>
      </section>
      <section v-if="!hidden && (trophy.title_reward || isMastery)">
        <h4 class="ttr-label">{{ $t('portal.admin.debug.rewards') }}</h4>
        <p v-if="trophy.title_reward" class="ttr-text">
          {{ $t('portal.admin.debug.rewardTitle', { title: $t(trophy.title_reward) }) }}
        </p>
        <p v-if="isMastery" class="ttr-text">{{ $t('portal.profile.avatarEffectReward') }}</p>
      </section>
      <section>
        <h4 class="ttr-label">{{ $t('portal.admin.debug.holders') }}</h4>
        <TrophyHolders :trophy="trophy" />
      </section>
    </div>
  </li>
</template>

<script setup>
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronRight } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import TrophyHolders from '@/components/portal/admin/debug/TrophyHolders.vue'
import TrophyRarity from '@/components/portal/admin/debug/TrophyRarity.vue'
import TrophyStanding from '@/components/portal/admin/debug/TrophyStanding.vue'
import { shownValues } from '@/composables/portal/useTrophyCatalogue'
import { TROPHY_CATEGORY } from '@/constants/achievements'
import { localizedNumber, signedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  trophy: { type: Object, required: true },
  /** How far the member chosen is, null without one. */
  standing: { type: Object, default: null },
  /** A secret trophy nobody asked to reveal. */
  hidden: { type: Boolean, default: false },
})
defineEmits(['reveal'])

const { t } = useI18n()
const panelId = useId()
const isOpen = ref(false)
const isMastery = computed(() => props.trophy.category === TROPHY_CATEGORY.MASTERY)

const howTo = computed(() => {
  // What a Master asks for depends on who asks.
  const threshold = props.standing?.threshold ?? props.trophy.threshold
  const { rule, values } = props.trophy.how_to
  return t(
    `portal.admin.debug.howTo.${rule}`,
    { ...shownValues(values), threshold: localizedNumber(threshold) },
    threshold,
  )
})

// The button leaves as it is pressed: the text it was hiding takes the focus.
const textRef = ref(null)
watch(
  () => props.hidden,
  async hidden => {
    if (hidden || !isOpen.value) return
    await nextTick()
    textRef.value.focus()
  },
)
</script>

<style scoped>
.ttr + .ttr {
  border-top: var(--border-width-thin) solid var(--border);
}
.ttr-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: var(--space-1) var(--space-2);
  align-items: center;
  width: 100%;
  min-height: var(--touch-target);
  padding: var(--space-2) var(--space-1);
  font-family: inherit;
  font-size: var(--text-sm);
  color: var(--text-primary);
  text-align: left;
  cursor: pointer;
  background: none;
  border: none;
  border-radius: var(--radius-sm);
}
.ttr-head:focus-visible {
  outline: var(--focus-ring);
  outline-offset: calc(-1 * var(--focus-ring-width));
}
@media (hover: hover) {
  .ttr-head:hover {
    background: var(--surface-1);
  }
}
.ttr-chevron {
  color: var(--text-muted);
  transition: var(--transition-transform);
}
.ttr-head[aria-expanded='true'] .ttr-chevron {
  transform: rotate(90deg);
}
.ttr-tier {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  align-items: center;
}
.ttr-xp {
  justify-self: end;
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  color: var(--accent-300);
}
.ttr-share {
  grid-column: 2;
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
}
.ttr-standing {
  justify-self: end;
}
.ttr-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-1) var(--space-1) var(--space-4) var(--space-6);
}
.ttr-label {
  margin: 0 0 var(--space-1);
  font-size: var(--text-xs);
  font-weight: var(--font-bold);
  color: var(--text-muted);
}
.ttr-text {
  max-width: 70ch;
  margin: 0;
  font-size: var(--text-sm);
  line-height: var(--lh-normal);
  color: var(--text-primary);
}
.ttr-text:focus {
  outline: none;
}
@media (min-width: 768px) {
  .ttr-head {
    grid-template-columns: auto minmax(0, 1fr) 72px 150px;
  }
  .ttr-head:has(.ttr-standing) {
    grid-template-columns: auto minmax(0, 1fr) 72px 150px 180px;
  }
  .ttr-xp,
  .ttr-share {
    grid-column: auto;
    text-align: right;
  }
}
@media (prefers-reduced-motion: reduce) {
  .ttr-chevron {
    transition: none;
  }
}
</style>
