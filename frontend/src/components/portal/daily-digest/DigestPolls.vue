<template>
  <section
    ref="rootRef"
    :aria-label="$t('portal.polls.section')"
    @pointerdown.capture="notePress"
    @keydown.capture="notePress"
    @click.capture="dropEarly"
  >
    <div v-if="!compact" class="dd-sh">
      <h2 class="dd-st">{{ $t('portal.polls.section') }}</h2>
    </div>
    <div class="ppl-list">
      <PollCard
        v-for="poll in polls"
        :key="poll.id"
        :poll="poll"
        :compact="compact"
        @choices="noteMove"
      />
    </div>
  </section>
</template>

<script setup>
import { ref } from 'vue'
import PollCard from '@/components/portal/polls/PollCard.vue'
import { usePolls } from '@/composables/portal/usePolls'
import { useSettledChoices } from '@/composables/portal/useSettledChoices'
import { useRegularRefresh } from '@/composables/useRegularRefresh'
import { POLL_REFRESH_MS } from '@/constants/polls'

defineProps({
  compact: { type: Boolean, default: false },
})

const rootRef = ref(null)
const { polls, refresh } = usePolls()
const { noteMove, notePress, dropEarly } = useSettledChoices(rootRef)
useRegularRefresh(refresh, POLL_REFRESH_MS)
</script>
