<template>
  <!-- A click here does not fold the row back: one may be reading, or trying again. -->
  <div class="ta-details" aria-live="polite" :aria-busy="!details && !failed" @click.stop>
    <p v-if="failed" class="ta-details-text">
      {{ $t('portal.profile.trophyDetails.failed') }}
      <button type="button" class="ta-details-retry" @click="load(trophyId)">
        {{ $t('common.retry') }}
      </button>
    </p>
    <p v-else-if="!details" class="ta-details-text">{{ $t('common.loading') }}</p>
    <template v-else>
      <p v-if="!names.length" class="ta-details-text">
        {{ $t('portal.profile.trophyDetails.none') }}
      </p>
      <template v-else>
        <p :id="titleId" class="ta-details-title">
          {{ $t(`portal.profile.trophyDetails.counted.${details.kind}`, names.length) }}
        </p>
        <ul class="ta-details-list" :aria-labelledby="titleId">
          <li v-for="(name, i) in names" :key="i">{{ name }}</li>
        </ul>
      </template>
      <p v-if="left" class="ta-details-text">
        {{ unlocked ? $t('portal.profile.trophyDetails.kept') : left }}
      </p>
      <p v-if="left && !unlocked && since" class="ta-details-text">
        {{ $t('portal.profile.trophyDetails.since', { date: since }) }}
      </p>
    </template>
  </div>
</template>

<script setup>
import { useId } from 'vue'
import { useTrophyDetails } from '@/composables/portal/useTrophyDetails'

const props = defineProps({
  trophyId: { type: String, required: true },
  unlocked: { type: Boolean, default: false },
})

const titleId = useId()
const { details, failed, names, left, since, load } = useTrophyDetails()
load(props.trophyId)
</script>
