<template>
  <div
    ref="rootRef"
    class="ppl-votes"
    role="group"
    tabindex="-1"
    :aria-label="$t(isWritten ? 'portal.polls.answersTitle' : 'portal.polls.votesTitle')"
  >
    <p v-if="!poll.voters" class="ppl-none">
      {{ $t(noneKey) }}
    </p>
    <PollAnswers
      v-else-if="isWritten"
      :poll-id="poll.id"
      :pick="0"
      :votes="poll.voters"
      :label="poll.question"
    />
    <ul v-else class="ppl-rows">
      <li v-for="row in rows" :key="row.pick">
        <component
          :is="row.unfolds ? 'button' : 'div'"
          class="ppl-row"
          :type="row.unfolds ? 'button' : null"
          :aria-expanded="row.unfolds ? openPick === row.pick : null"
          :aria-controls="row.unfolds ? `${uid}-${row.pick}` : null"
          @click="row.unfolds && toggle(row.pick)"
        >
          <span class="ppl-row-label">
            <span dir="auto">{{ row.label }}</span>
            <span v-if="mine.includes(row.pick)" class="ppl-mine">
              {{ $t('portal.polls.yourVote') }}
            </span>
            <span v-if="row.leading" class="ppl-ahead">{{ $t('portal.polls.ahead') }}</span>
          </span>
          <span class="ppl-row-votes">
            {{ $t('portal.polls.count.votes', { n: localizedNumber(row.votes) }, row.votes) }}
            · {{ $t('portal.polls.share', { n: row.share }) }}
          </span>
          <span
            v-if="row.unfolds"
            class="dd-chev"
            :class="{ 'dd-chev--up': openPick === row.pick }"
          >
            <ChevronDown :size="16" aria-hidden="true" />
          </span>
          <span class="dd-bar ppl-bar" aria-hidden="true">
            <span class="dd-bar-fill dd-bar-fill--level" :style="{ width: `${row.share}%` }" />
          </span>
        </component>
        <div
          v-if="row.unfolds && openPick === row.pick"
          :id="`${uid}-${row.pick}`"
          class="ppl-open"
        >
          <PollAnswers :poll-id="poll.id" :pick="row.pick" :votes="row.votes" :label="row.label" />
        </div>
      </li>
    </ul>
    <p v-if="poll.voters && poll.multiple" class="ppl-hint">
      {{ $t('portal.polls.multipleShares') }}
    </p>
  </div>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from 'lucide-vue-next'
import PollAnswers from '@/components/portal/polls/PollAnswers.vue'
import { localizedNumber } from '@/utils/localizedNumber'
import { isWrittenPoll, pollRows } from '@/utils/portal/polls'

const props = defineProps({
  poll: { type: Object, required: true },
  /** The answers of the reader, by place. */
  mine: { type: Array, default: () => [] },
  /** Nothing unfolds: neither names nor texts. */
  numbersOnly: { type: Boolean, default: false },
})

const { t } = useI18n()
const uid = useId()
const rootRef = ref(null)
// One at a time, and still open when the votes are read again.
const openPick = ref(null)
const isWritten = computed(() => isWrittenPoll(props.poll))
const noneKey = computed(() => {
  if (!props.poll.open) return 'portal.polls.nobody'
  return isWritten.value ? 'portal.polls.noAnswer' : 'portal.polls.noVote'
})
const rows = computed(() => {
  const all = pollRows(props.poll, t('portal.polls.other'))
  return props.numbersOnly ? all.map(row => ({ ...row, unfolds: false })) : all
})

function toggle(pick) {
  openPick.value = openPick.value === pick ? null : pick
}

defineExpose({
  focus() {
    rootRef.value.focus({ preventScroll: true })
    // WebKit leaves it out of the screen otherwise.
    rootRef.value.scrollIntoView?.({ block: 'nearest' })
  },
})
</script>
