<template>
  <div class="dd-box wz-plan">
    <ol :aria-label="$t('portal.wizard.welcome.planLabel')">
      <li v-for="step in PLAN" :key="step" :class="{ 'is-opt': OPTIONAL.includes(step) }">
        {{ $t(`portal.wizard.welcome.plan.${step}`) }}
      </li>
    </ol>
  </div>
  <p class="wz-time">{{ $t('portal.wizard.welcome.note') }}</p>
</template>

<script setup>
import { FULL_TOUR, WIZARD_STEP as S } from '@/constants/portalOnboarding'

// The counted steps, as the tour walks them, the optional ones marked.
const PLAN = FULL_TOUR.filter(step => step !== S.WELCOME && step !== S.DONE)
const OPTIONAL = [S.NOTIFICATIONS, S.GENRES, S.AVATAR]
</script>
