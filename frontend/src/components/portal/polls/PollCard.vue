<template>
  <article
    class="ppl"
    :class="{ 'ppl--compact': compact, 'ppl--new': isNew }"
    :aria-labelledby="questionId"
  >
    <p class="ppl-meta">
      <span v-if="isNew" class="dd-new-pill">
        <span class="dd-new-dot" />
        {{ $t('portal.dailyDigest.news.new') }}
      </span>
      <span class="dd-badge dd-badge--event">
        {{ $t(poll.open ? 'portal.polls.badge' : 'portal.polls.badgeOver') }}
      </span>
      <span class="ppl-when">{{ facts }}</span>
    </p>
    <component
      :is="compact ? 'h2' : 'h3'"
      :id="questionId"
      ref="questionRef"
      class="ppl-question"
      tabindex="-1"
      dir="auto"
    >
      {{ poll.question }}
    </component>
    <p v-if="poll.description" class="ppl-description" dir="auto">{{ poll.description }}</p>
    <p v-if="note" class="ppl-note">{{ note }}</p>

    <PollVotes v-if="view === VOTES" ref="viewRef" :poll="poll" :mine="ownPicks" />
    <PollVote
      v-else-if="view === VOTE"
      ref="viewRef"
      :poll="poll"
      :compact="compact"
      :own="own"
      :choice="choice"
      :busy="busy"
      :failed="!!message?.failed"
      @edit="onEdit"
      @send="submit"
    />

    <!-- Always there: a region that appears with its text is not read out. -->
    <p
      class="ppl-message"
      :class="{ 'ppl-message--error': message?.failed }"
      role="status"
      aria-live="polite"
    >
      {{ message?.text }}
    </p>
    <button v-if="otherView" type="button" class="ppl-switch" @click="show(otherView)">
      {{ switchLabel }}
    </button>
  </article>
</template>

<script setup>
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import PollVote from '@/components/portal/polls/PollVote.vue'
import PollVotes from '@/components/portal/polls/PollVotes.vue'
import { resolveScopedError } from '@/composables/useApi'
import { usePolls } from '@/composables/portal/usePolls'
import { useToast } from '@/composables/useToast'
import { POLL_OUTCOME } from '@/constants/polls'
import { TOAST_TYPE } from '@/constants/toast'
import { localizedNumber } from '@/utils/localizedNumber'
import { countKey, isWrittenPoll, pollEnd } from '@/utils/portal/polls'
import '@/assets/styles/portal/polls.css'

const props = defineProps({
  poll: { type: Object, required: true },
  compact: { type: Boolean, default: false },
})
// `choices`: they just came up, or no longer say the same.
const emit = defineEmits(['choices'])

const VOTE = 'vote'
const VOTES = 'votes'

const { t } = useI18n()
const { showToast } = useToast()
const { polls, pointed, ownAnswer, choiceOf, edit, send } = usePolls()

const questionId = useId()
const viewRef = ref(null)
const questionRef = ref(null)
const busy = ref(false)
/** { text, failed } of the last answer sent. */
const message = ref(null)
/** The view the reader asked for, until they answer. */
const asked = ref(null)

const own = computed(() => ownAnswer(props.poll))
const ownPicks = computed(() => own.value?.answer?.picks ?? [])
const choice = computed(() => choiceOf(props.poll))
const isWritten = computed(() => isWrittenPoll(props.poll))
const isNew = computed(() => props.poll.open && !props.poll.answered)

const isElsewhere = computed(() => own.value?.here === false)
const isRemoved = computed(() => own.value?.here === true && !own.value.answer)
const canVote = computed(() => props.poll.open && !isElsewhere.value)
const canSee = computed(() => props.poll.votes !== null)

const view = computed(() => {
  if (!canVote.value) return canSee.value ? VOTES : null
  if (!canSee.value) return VOTE
  return asked.value ?? (isNew.value || isRemoved.value ? VOTE : VOTES)
})
const otherView = computed(() => {
  if (!canVote.value || !canSee.value) return null
  return view.value === VOTE ? VOTES : VOTE
})
const switchLabel = computed(() => {
  const kind = isWritten.value ? 'written' : 'choice'
  return t(`portal.polls.${otherView.value === VOTES ? 'see' : 'back'}.${kind}`)
})

watch(
  [view, () => props.poll.revision],
  () => {
    if (view.value === VOTE) emit('choices')
  },
  { immediate: true },
)

const facts = computed(() => {
  const { poll } = props
  const end = pollEnd(poll)
  const left = () => t(end.leftKey, { n: localizedNumber(end.left) }, end.left)
  let when = t('portal.polls.over', { date: end.date })
  if (poll.open) when = props.compact ? left() : t('portal.polls.until', { date: end.date })
  return [
    when,
    t(countKey(poll), { n: localizedNumber(poll.voters) }, poll.voters),
    poll.anonymous && t('portal.polls.anonymous'),
  ]
    .filter(Boolean)
    .join(' · ')
})

const note = computed(() => {
  if (isElsewhere.value) return t('portal.polls.elsewhere')
  return isRemoved.value && props.poll.open ? t('portal.polls.removed') : ''
})

// A notification led here: the window opens on this poll, not on its top. After the
// window itself, which takes the focus as it opens.
watch(
  pointed,
  async pollId => {
    if (pollId !== props.poll.id) return
    pointed.value = null
    await nextTick()
    questionRef.value?.focus({ preventScroll: true })
    questionRef.value?.closest('.ppl').scrollIntoView?.({ block: 'start' })
  },
  { immediate: true, flush: 'post' },
)

/** The buttons of the view that leaves go with it: the one that comes takes the focus. */
async function focusView() {
  await nextTick()
  viewRef.value?.focus()
}

function show(next) {
  message.value = null
  asked.value = next
  focusView()
}

function onEdit(changes) {
  message.value = null
  edit(props.poll, changes)
}

function savedText(xp) {
  const kind = isWritten.value ? 'written' : 'choice'
  const saved = t(`portal.polls.saved.${kind}`)
  if (xp) return `${saved} ${t('portal.polls.paid', { xp: localizedNumber(xp) })}`
  // The view that said when it comes leaves for the votes.
  const { reward } = props.poll
  if (!reward?.at_end || !canSee.value) return saved
  return `${saved} ${t('portal.polls.reward.waiting', { xp: reward.xp })}`
}

const failedText = ({ outcome, code }) => {
  if (outcome === POLL_OUTCOME.UNKNOWN) return t('portal.polls.unknown')
  return resolveScopedError('portal.polls.refused', code, 'portal.polls.notSent')
}

async function submit() {
  if (busy.value) return
  busy.value = true
  message.value = null
  const result = await send(props.poll)
  busy.value = false
  if (result.outcome === POLL_OUTCOME.SAVED) {
    asked.value = null
    message.value = { text: savedText(result.xp) }
  } else {
    message.value = { text: failedText(result), failed: true }
    // Its card left with it: the words need another place.
    if (!polls.value.some(poll => poll.id === props.poll.id)) {
      showToast(message.value.text, TOAST_TYPE.ERR)
    }
  }
  focusView()
}
</script>
