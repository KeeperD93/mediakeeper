<template>
  <li class="apr">
    <div class="apr-head">
      <h3 class="apr-question">{{ poll.question }}</h3>
      <span class="apr-count">
        {{ $t(countKey(poll), { n: localizedNumber(poll.voters) }, poll.voters) }}
      </span>
    </div>
    <p class="apr-meta">
      {{
        poll.open
          ? $t('portal.admin.polls.endsOn', {
              date: end.date,
              left: $t(end.leftKey, { n: localizedNumber(end.left) }, end.left),
            })
          : $t('portal.admin.polls.endedOn', { date: end.date })
      }}
    </p>
    <ul class="apr-facts">
      <li v-for="fact in facts" :key="fact" class="apr-fact">{{ fact }}</li>
    </ul>

    <div class="apr-actions">
      <MkButton
        variant="ghost"
        size="sm"
        class="mk-touch-mobile"
        :aria-expanded="isOpen"
        :aria-controls="panelId"
        @click="isOpen = !isOpen"
      >
        {{ $t(isOpen ? 'portal.admin.polls.hideResults' : 'portal.admin.polls.showResults') }}
      </MkButton>
      <MkButton
        v-if="poll.open"
        variant="ghost"
        size="sm"
        icon="pencil"
        class="mk-touch-mobile"
        :disabled="busy || !poll.can_be_corrected"
        @click="$emit('correct')"
      >
        {{ $t('portal.admin.polls.correct') }}
      </MkButton>
      <MkButton
        v-if="poll.open"
        variant="ghost"
        size="sm"
        class="mk-touch-mobile"
        :disabled="busy"
        @click="$emit('close')"
      >
        {{ $t('portal.admin.polls.close') }}
      </MkButton>
      <MkButton
        variant="ghost"
        size="sm"
        icon="trash-2"
        class="mk-touch-mobile"
        :disabled="busy"
        @click="$emit('remove')"
      >
        {{ $t('common.delete') }}
      </MkButton>
    </div>
    <p v-if="poll.open && !poll.can_be_corrected" class="apr-note">
      {{ $t('portal.admin.polls.fixed') }}
    </p>

    <div v-if="isOpen" :id="panelId" class="apr-panel">
      <p v-if="poll.description" class="apr-description">{{ poll.description }}</p>
      <PollResults :poll="poll" :remove-text="removeText" @changed="$emit('changed')" />
    </div>
  </li>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import PollResults from '@/components/portal/admin/polls/PollResults.vue'
import { localizedNumber } from '@/utils/localizedNumber'
import { countKey, isWrittenPoll, pollEnd } from '@/utils/portal/polls'

const props = defineProps({
  poll: { type: Object, required: true },
  /** Something is being done to this one. */
  busy: { type: Boolean, default: false },
  removeText: { type: Function, required: true },
})
defineEmits(['correct', 'close', 'remove', 'changed'])

const { t } = useI18n()
const panelId = useId()
const isOpen = ref(false)
const end = computed(() => pollEnd(props.poll))

const facts = computed(() => {
  const { poll } = props
  const k = key => t(`portal.admin.polls.facts.${key}`)
  return [
    t(`portal.admin.polls.audience.${poll.audience}`),
    k(poll.anonymous ? 'anonymous' : 'named'),
    isWrittenPoll(poll) && k('written'),
    poll.multiple && k('multiple'),
    !poll.results_visible && k('hidden'),
    poll.results_visible && !poll.anonymous && !poll.names_visible && k('namesHidden'),
    poll.result_days
      ? t('portal.admin.polls.facts.resultDays', { n: poll.result_days }, poll.result_days)
      : poll.results_visible && k('resultNever'),
  ].filter(Boolean)
})
</script>

<style scoped>
.apr {
  padding: var(--space-4);
  border: var(--border-width-thin) solid var(--border);
  border-radius: var(--radius-card);
  background: var(--surface-2);
}
.apr-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-1) var(--space-3);
}
.apr-question {
  flex: 1 1 200px;
  min-width: 0;
  margin: 0;
  color: var(--text-primary);
  font-size: var(--text-base);
  font-weight: var(--font-bold);
  overflow-wrap: anywhere;
}
.apr-count {
  color: var(--accent-300);
  font-size: var(--text-sm);
  font-weight: var(--font-bold);
  font-variant-numeric: tabular-nums;
}
.apr-meta {
  margin: var(--space-1) 0 0;
  color: var(--text-muted);
  font-size: var(--text-sm);
}
.apr-facts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-2);
  margin: var(--space-2) 0 0;
  padding: 0;
  list-style: none;
}
.apr-fact {
  padding: var(--space-half) var(--space-2);
  border-radius: var(--radius-sm);
  background: var(--surface-3);
  color: var(--text-secondary);
  font-size: var(--text-xs);
}
.apr-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-3);
}
.apr-note {
  margin: var(--space-2) 0 0;
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.apr-panel {
  margin-top: var(--space-4);
  padding-top: var(--space-4);
  border-top: var(--border-width-thin) solid var(--border);
}
.apr-description {
  margin: 0 0 var(--space-3);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
