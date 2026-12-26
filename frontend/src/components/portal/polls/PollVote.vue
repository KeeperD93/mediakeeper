<template>
  <form class="ppl-form" :aria-busy="busy" @submit.prevent="submit">
    <!-- Out of the Tab order: given the focus when the view comes back. -->
    <fieldset ref="fieldsRef" class="ppl-fields" tabindex="-1">
      <legend class="sr-only">{{ poll.question }}</legend>

      <div v-if="oneTouch" class="ppl-chips" :class="{ 'ppl-chips--long': isLong }">
        <button
          v-for="(label, pick) in labels"
          :key="pick"
          type="button"
          class="ppl-chip"
          :class="{ 'ppl-chip--on': lit.includes(pick) }"
          :aria-pressed="lit.includes(pick)"
          dir="auto"
          @click="touch(pick)"
        >
          {{ label }}
        </button>
      </div>
      <div
        v-else-if="poll.options.length"
        class="ppl-options"
        :class="{ 'ppl-options--long': isLong }"
      >
        <label
          v-for="(label, pick) in labels"
          :key="pick"
          class="ppl-option"
          :class="{ 'ppl-option--on': choice.picks.includes(pick) }"
        >
          <input
            class="ppl-mark"
            :type="poll.multiple ? 'checkbox' : 'radio'"
            :name="groupName"
            :checked="choice.picks.includes(pick)"
            @change="toggle(pick)"
          />
          <span dir="auto">{{ label }}</span>
        </label>
      </div>

      <div v-if="isWriting" class="ppl-write">
        <label :for="textId" class="ppl-write-label">{{ $t('portal.polls.yourAnswer') }}</label>
        <textarea
          :id="textId"
          ref="textRef"
          class="ppl-text"
          rows="3"
          dir="auto"
          :maxlength="POLL_ANSWER_MAX"
          :aria-describedby="leftId"
          :value="choice.text"
          @input="$emit('edit', { picks: writtenPicks, text: $event.target.value })"
        />
        <span :id="leftId" class="ppl-left">
          {{ $t('portal.polls.length', { n: choice.text.length, max: POLL_ANSWER_MAX }) }}
        </span>
      </div>
    </fieldset>

    <div class="ppl-told">
      <p v-if="poll.multiple">{{ $t('portal.polls.several') }}</p>
      <p>{{ privacyText(poll, t) }}</p>
      <p v-if="poll.anonymous && isWriting">{{ $t('portal.polls.writingWarning') }}</p>
      <p v-if="poll.anonymous && poll.answered">{{ $t('portal.polls.changeHere') }}</p>
      <p v-if="reward" class="ppl-reward">{{ reward }}</p>
    </div>

    <div class="ppl-foot">
      <p v-if="oneTouch && !isWriting" class="ppl-hint">
        {{ $t(poll.answered ? 'portal.polls.touchToChange' : 'portal.polls.touchToVote') }}
      </p>
      <button v-else type="submit" class="dd-cta" :disabled="!canSend">{{ sendLabel }}</button>
      <span v-if="leading" class="ppl-leading">{{ leading }}</span>
    </div>
  </form>
</template>

<script setup>
import { computed, nextTick, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { sameAnswer } from '@/composables/portal/usePolls'
import { POLL_ANSWER_MAX } from '@/constants/polls'
import { isLongPoll, isWrittenPoll, placeToWrite, privacyText } from '@/utils/portal/polls'

const props = defineProps({
  poll: { type: Object, required: true },
  compact: { type: Boolean, default: false },
  /** The answer already in place, null without one (`usePolls`). */
  own: { type: Object, default: null },
  /** { picks, text }: what is picked now, sent or not. */
  choice: { type: Object, required: true },
  busy: { type: Boolean, default: false },
  /** The answer just sent did not go through, which the card says. */
  failed: { type: Boolean, default: false },
})
const emit = defineEmits(['edit', 'send'])

const { t } = useI18n()
const groupName = useId()
const textId = useId()
const leftId = useId()
const fieldsRef = ref(null)
const textRef = ref(null)

const isWritten = computed(() => isWrittenPoll(props.poll))
const isLong = computed(() => isLongPoll(props.poll))
const writePlace = computed(() => placeToWrite(props.poll))
const isWriting = computed(() => isWritten.value || props.choice.picks.includes(writePlace.value))
/** Writing alone picks the place to write. */
const writtenPicks = computed(() => (isWritten.value ? [writePlace.value] : props.choice.picks))
const labels = computed(() =>
  props.poll.free_text ? [...props.poll.options, t('portal.polls.other')] : props.poll.options,
)
// Buttons, never radios: each arrow of the keyboard would send a vote.
const oneTouch = computed(() => props.compact && !isWritten.value && !props.poll.multiple)
// There, what is lit was voted: what was only picked, in the other view, must not look like it.
const lit = computed(() => {
  const { choice, own, busy, failed } = props
  return busy || failed || isWriting.value ? choice.picks : (own?.answer?.picks ?? [])
})

const canSend = computed(() => {
  const { picks, text } = props.choice
  if (!picks.length || (isWriting.value && !text.trim())) return false
  if (!props.own?.answer) return true
  const sent = isWriting.value ? props.choice : { picks }
  return !sameAnswer(sent, props.own.answer)
})
const sendLabel = computed(() => {
  const kind = isWritten.value ? 'written' : 'choice'
  return t(`portal.polls.${props.own?.answer ? 'change' : 'send'}.${kind}`)
})
const reward = computed(() => {
  const { reward: due, answered } = props.poll
  if (!due) return ''
  if (!due.at_end) return t('portal.polls.reward.atOnce', { xp: due.xp })
  return t(`portal.polls.reward.${answered ? 'waiting' : 'atEnd'}`, { xp: due.xp })
})
const leading = computed(() => {
  const names = props.poll.leading.map(pick => labels.value[pick])
  if (!names.length) return ''
  return t(`portal.polls.${names.length > 1 ? 'tied' : 'leading'}`, { names: names.join(', ') })
})

// The focus stays: the arrows of the keyboard pick as they walk along the answers.
function toggle(place) {
  const { picks } = props.choice
  if (!props.poll.multiple) emit('edit', { picks: [place] })
  else if (picks.includes(place)) emit('edit', { picks: picks.filter(one => one !== place) })
  else emit('edit', { picks: [...picks, place] })
}

async function touch(place) {
  if (props.busy) return
  emit('edit', { picks: [place] })
  if (place === writePlace.value) {
    await nextTick()
    textRef.value?.focus()
  } else if (!sameAnswer({ picks: [place] }, props.own?.answer)) emit('send')
}

function submit() {
  if (canSend.value) emit('send')
}

defineExpose({
  /** On what is picked, else on the first answer. */
  focus() {
    const fields = fieldsRef.value
    const target =
      fields.querySelector(':checked, [aria-pressed="true"]') ??
      fields.querySelector('input, textarea, button') ??
      fields
    target.focus()
    target.scrollIntoView?.({ block: 'nearest' })
  },
})
</script>
