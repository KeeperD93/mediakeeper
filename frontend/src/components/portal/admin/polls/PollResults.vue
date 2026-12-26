<template>
  <div class="aps">
    <p v-if="!poll.voters" class="aps-note">
      {{ $t(poll.open ? 'portal.admin.polls.noAnswerYet' : 'portal.admin.polls.noAnswer') }}
    </p>
    <PollAnswerList
      v-else-if="isWrittenPoll(poll)"
      :poll-id="poll.id"
      :pick="0"
      :votes="poll.voters"
      :label="poll.question"
      :remove-text="removeText"
      @changed="$emit('changed')"
    />
    <ul v-else class="aps-list">
      <li v-for="row in rows" :key="row.pick" class="aps-row">
        <component
          :is="row.unfolds ? 'button' : 'div'"
          class="aps-bar"
          :class="{ 'aps-bar--button': row.unfolds }"
          :type="row.unfolds ? 'button' : null"
          :aria-expanded="row.unfolds ? openPick === row.pick : null"
          :aria-controls="row.unfolds ? `${uid}-${row.pick}` : null"
          @click="row.unfolds && toggle(row.pick)"
        >
          <span class="aps-label">
            {{ row.label }}
            <span v-if="row.leading" class="aps-leading">
              {{ $t('portal.admin.polls.leading') }}
            </span>
          </span>
          <span class="aps-votes">
            {{ $t('portal.polls.count.votes', { n: localizedNumber(row.votes) }, row.votes) }}
            · {{ $t('portal.polls.share', { n: row.share }) }}
          </span>
          <ChevronDown v-if="row.unfolds" class="aps-chevron" :size="16" aria-hidden="true" />
          <span class="aps-track" aria-hidden="true">
            <span class="aps-fill" :style="{ width: `${row.share}%` }" />
          </span>
        </component>
        <div
          v-if="row.unfolds && openPick === row.pick"
          :id="`${uid}-${row.pick}`"
          class="aps-open"
        >
          <PollAnswerList
            :poll-id="poll.id"
            :pick="row.pick"
            :votes="row.votes"
            :label="row.label"
            :remove-text="removeText"
            @changed="$emit('changed')"
          />
        </div>
      </li>
    </ul>
    <p v-if="poll.voters && poll.multiple" class="aps-note">
      {{ $t('portal.polls.multipleShares') }}
    </p>
    <p v-if="poll.voters && poll.anonymous" class="aps-note">
      {{ $t('portal.admin.polls.anonymousNames') }}
    </p>
  </div>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from 'lucide-vue-next'
import PollAnswerList from '@/components/portal/admin/polls/PollAnswerList.vue'
import { localizedNumber } from '@/utils/localizedNumber'
import { isWrittenPoll, pollRows } from '@/utils/portal/polls'

const props = defineProps({
  poll: { type: Object, required: true },
  removeText: { type: Function, required: true },
})
defineEmits(['changed'])

const { t } = useI18n()
const uid = useId()
const openPick = ref(null)
const rows = computed(() => pollRows(props.poll, t('portal.polls.other')))

function toggle(pick) {
  openPick.value = openPick.value === pick ? null : pick
}
</script>

<style scoped>
.aps-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
.aps-bar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  width: 100%;
  padding: var(--space-1) 0;
  border: none;
  background: none;
  color: var(--text-primary);
  font-family: inherit;
  font-size: var(--text-sm);
  text-align: left;
}
.aps-bar--button {
  min-height: var(--touch-target);
  cursor: pointer;
}
.aps-bar:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
  border-radius: var(--radius-sm);
}
.aps-label {
  overflow-wrap: anywhere;
}
.aps-leading {
  margin-left: var(--space-1);
  color: var(--accent-300);
  font-size: var(--text-xs);
  font-weight: var(--font-bold);
}
.aps-votes {
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.aps-chevron {
  color: var(--text-muted);
  transition: var(--transition-transform);
}
.aps-bar[aria-expanded='true'] .aps-chevron {
  transform: rotate(180deg);
}
.aps-track {
  grid-column: 1 / -1;
  height: 8px;
  overflow: hidden;
  border-radius: var(--radius-pill);
  background: var(--surface-3);
}
.aps-fill {
  display: block;
  height: 100%;
  border-radius: var(--radius-pill);
  background: var(--accent-500);
  transition: width var(--duration-slow) var(--ease-out);
}
.aps-open {
  padding: var(--space-2) 0 var(--space-2) var(--space-3);
}
.aps-note {
  margin: var(--space-3) 0 0;
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.aps > .aps-note:first-child {
  margin-top: 0;
}
@media (prefers-reduced-motion: reduce) {
  .aps-chevron,
  .aps-fill {
    transition: none;
  }
}
</style>
