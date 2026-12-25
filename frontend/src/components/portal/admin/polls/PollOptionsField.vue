<template>
  <fieldset class="apo">
    <legend class="pt-field-label">
      {{ $t('portal.admin.polls.options', { min: POLL_MIN_OPTIONS, max: POLL_MAX_OPTIONS }) }}
    </legend>
    <div v-for="(option, index) in options" :key="option.id" class="apo-row">
      <input
        :ref="el => (inputs[option.id] = el)"
        v-model="option.text"
        class="pt-input apo-input"
        :maxlength="POLL_OPTION_MAX"
        :aria-label="$t('portal.admin.polls.option', { n: index + 1 })"
      />
      <MkButton
        variant="icon"
        icon="trash-2"
        class="mk-touch-mobile"
        :aria-label="$t('portal.admin.polls.removeOption', { n: index + 1 })"
        :disabled="options.length <= POLL_MIN_OPTIONS"
        @click="remove(index)"
      />
    </div>
    <MkButton
      v-if="options.length < POLL_MAX_OPTIONS"
      variant="ghost"
      size="sm"
      icon="plus"
      class="mk-touch-mobile apo-add"
      @click="add"
    >
      {{ $t('portal.admin.polls.addOption') }}
    </MkButton>
  </fieldset>
</template>

<script setup>
import { nextTick } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import { POLL_MAX_OPTIONS, POLL_MIN_OPTIONS, POLL_OPTION_MAX } from '@/constants/polls'
import { newOption } from '@/utils/portal/pollForm'

/** The answers to choose from, each with an id: one taken out must not hand its text to the next. */
const options = defineModel({ type: Array, required: true })
const inputs = {}

async function focusOn(index) {
  await nextTick()
  inputs[options.value[index].id]?.focus()
}

function add() {
  options.value.push(newOption())
  focusOn(options.value.length - 1)
}

function remove(index) {
  options.value.splice(index, 1)
  focusOn(Math.min(index, options.value.length - 1))
}
</script>

<style scoped>
.apo {
  min-width: 0;
  margin: var(--space-3) 0 0;
  padding: 0;
  border: none;
}
.apo-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-bottom: var(--space-2);
}
.apo-input {
  min-width: 0;
  min-height: var(--touch-target);
}
@media (min-width: 768px) {
  .apo-input {
    min-height: 0;
  }
}
</style>
