<template>
  <span class="yst-number">
    <!-- Read out as it ends, not as it counts. -->
    <span class="sr-only">{{ localizedNumber(value) }}</span>
    <span aria-hidden="true"><CountUp :value="value" :duration="calm ? 0 : 1500" /></span>
  </span>
</template>

<script setup>
import { inject } from 'vue'
import CountUp from '@/components/portal/CountUp.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { localizedNumber } from '@/utils/localizedNumber'

defineProps({ value: { type: Number, required: true } })

const { calm } = inject(YEAR_STAGE)
</script>
