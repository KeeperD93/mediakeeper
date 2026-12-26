<template>
  <div class="ppl-answers">
    <p v-if="!items && !failed" class="ppl-none">{{ $t('common.loading') }}</p>
    <ul
      v-if="items"
      :class="hasTexts ? 'ppl-said' : 'ppl-names'"
      :aria-label="$t('portal.polls.answersTo', { label })"
    >
      <!-- Two answers may read the same: their place is all that tells them apart. -->
      <li v-for="(item, index) in items" :key="index">
        <span v-if="'name' in item" class="ppl-name" dir="auto">
          {{ item.name ?? $t('portal.polls.deletedAccount') }}
        </span>
        <span v-if="item.text" class="ppl-said-text" dir="auto">{{ item.text }}</span>
      </li>
    </ul>
    <p v-if="failed" class="ppl-none" role="alert">
      {{ $t('portal.polls.answersFailed') }}
      <button type="button" class="ppl-link" @click="items ? loadMore() : load()">
        {{ $t('common.retry') }}
      </button>
    </p>
    <button
      v-else-if="hasMore"
      type="button"
      class="ppl-link"
      :aria-busy="loading"
      @click="loading || loadMore()"
    >
      {{ $t(loading ? 'common.loading' : 'common.loadMore') }}
    </button>
  </div>
</template>

<script setup>
import { computed, onMounted, watch } from 'vue'
import { usePollAnswers } from '@/composables/portal/usePollAnswers'

const props = defineProps({
  pollId: { type: Number, required: true },
  pick: { type: Number, required: true },
  /** How many chose this answer: the list follows when it moves. */
  votes: { type: Number, required: true },
  label: { type: String, required: true },
})

const { items, loading, failed, hasMore, load, loadMore, refresh } = usePollAnswers(
  props.pollId,
  props.pick,
)
const hasTexts = computed(() => items.value.some(item => item.text))

onMounted(load)
watch(() => props.votes, refresh)
</script>
