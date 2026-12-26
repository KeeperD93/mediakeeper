<template>
  <section :aria-label="$t('portal.polls.section')">
    <div v-if="!compact" class="dd-sh">
      <h2 class="dd-st">{{ $t('portal.polls.section') }}</h2>
    </div>
    <div class="ppl-list">
      <PollCard v-for="poll in polls" :key="poll.id" :poll="poll" :compact="compact" />
    </div>
  </section>
</template>

<script setup>
import PollCard from '@/components/portal/polls/PollCard.vue'
import { usePolls } from '@/composables/portal/usePolls'
import { useRegularRefresh } from '@/composables/useRegularRefresh'
import { POLL_REFRESH_MS } from '@/constants/polls'

defineProps({
  compact: { type: Boolean, default: false },
})

const { polls, refresh } = usePolls()
useRegularRefresh(refresh, POLL_REFRESH_MS)
</script>
