<template>
  <article class="dd-more-item" :class="{ 'dd-more-item--open': isOpen }">
    <h2 class="pnp-head">
      <button
        type="button"
        class="dd-more-row"
        :aria-expanded="isOpen ? 'true' : 'false'"
        @click="isOpen = !isOpen"
      >
        <span class="dd-more-title" dir="auto">{{ item.question }}</span>
        <span class="dd-more-date">{{ date }}</span>
        <span class="dd-chev" :class="{ 'dd-chev--up': isOpen }">
          <ChevronDown :size="16" aria-hidden="true" />
        </span>
      </button>
    </h2>
    <div v-if="isOpen" class="dd-more-body">
      <p v-if="item.description" class="pnp-description" dir="auto">{{ item.description }}</p>
      <p class="pnp-facts">{{ facts }}</p>
      <PollVotes v-if="!isWrittenPoll(item)" :poll="item" numbers-only />
    </div>
  </article>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from 'lucide-vue-next'
import PollVotes from '@/components/portal/polls/PollVotes.vue'
import { localizedDate } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'
import { countKey, isWrittenPoll, pollEnd } from '@/utils/portal/polls'
import '@/assets/styles/portal/polls.css'

const props = defineProps({
  /** A poll that is over, whose result the members were shown. */
  item: { type: Object, required: true },
})

const { t } = useI18n()
const isOpen = ref(false)
const date = computed(() => localizedDate(props.item.ends_at, { dateStyle: 'medium' }))
const facts = computed(() => {
  const { item } = props
  return [
    t('portal.polls.over', { date: pollEnd(item).date }),
    t(countKey(item), { n: localizedNumber(item.voters) }, item.voters),
    item.anonymous && t('portal.polls.anonymous'),
  ]
    .filter(Boolean)
    .join(' · ')
})
</script>

<style scoped>
.pnp-head {
  margin: 0;
  font-size: inherit;
  font-weight: inherit;
}
.pnp-description {
  margin: 0 0 var(--portal-space-2);
  overflow-wrap: anywhere;
  white-space: pre-line;
}
.pnp-facts {
  margin: 0 0 var(--portal-space-2);
  color: var(--portal-text-muted-solid);
  font-size: var(--portal-text-xs);
}
</style>
