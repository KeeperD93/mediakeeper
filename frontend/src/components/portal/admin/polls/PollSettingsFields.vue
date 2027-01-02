<template>
  <div class="apg-pair">
    <div>
      <label class="pt-field-label" :for="`${uid}-hours`">
        {{ $t('portal.admin.polls.duration') }}
      </label>
      <select
        :id="`${uid}-hours`"
        v-model="form.hours"
        class="apg-select mk-select-chevron mk-touch-mobile"
      >
        <option v-for="hours in POLL_HOURS" :key="hours" :value="hours">
          {{ durationLabel(hours) }}
        </option>
      </select>
    </div>
    <div>
      <label class="pt-field-label" :for="`${uid}-audience`">
        {{ $t('portal.admin.polls.whoAnswers') }}
      </label>
      <select
        :id="`${uid}-audience`"
        v-model="form.audience"
        class="apg-select mk-select-chevron mk-touch-mobile"
      >
        <option v-for="audience in Object.values(POLL_AUDIENCE)" :key="audience" :value="audience">
          {{ audienceLabel(audience) }}
        </option>
      </select>
    </div>
  </div>

  <PopupSwitch v-model="form.anonymous" :label="$t('portal.admin.polls.anonymous')" />
  <PopupSwitch v-model="form.visible" :label="$t('portal.admin.polls.resultsVisible')" />
  <PopupSwitch
    v-if="form.visible && !form.anonymous"
    v-model="form.named"
    :label="$t('portal.admin.polls.namesVisible')"
  />
  <p v-if="warning" class="apg-warning" role="status">{{ warning }}</p>

  <template v-if="form.visible">
    <label class="pt-field-label" :for="`${uid}-result`">
      {{ $t('portal.admin.polls.resultShown') }}
    </label>
    <select
      :id="`${uid}-result`"
      v-model="form.resultDays"
      class="apg-select mk-select-chevron mk-touch-mobile"
    >
      <option v-for="days in POLL_RESULT_DAYS" :key="days" :value="days">
        {{ $t('portal.admin.polls.days', { n: days }, days) }}
      </option>
      <option :value="null">{{ $t('portal.admin.polls.never') }}</option>
    </select>
    <p v-if="form.resultDays" class="apg-hint">{{ $t('portal.admin.polls.resultKept') }}</p>
  </template>
</template>

<script setup>
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import PopupSwitch from '@/components/portal/admin/PopupSwitch.vue'
import { POLL_AUDIENCE, POLL_FEW_PEOPLE, POLL_HOURS, POLL_RESULT_DAYS } from '@/constants/polls'
import { localizedNumber } from '@/utils/localizedNumber'

/** What cannot change once the poll is out. */
const form = defineModel({ type: Object, required: true })
const props = defineProps({
  audiences: { type: Object, required: true },
})

const { t } = useI18n()
const uid = useId()

const durationLabel = hours =>
  hours < 48
    ? t('portal.admin.polls.hours', { n: hours }, hours)
    : t('portal.admin.polls.days', { n: hours / 24 }, hours / 24)

// How many they are is not known before the list was read.
function audienceLabel(audience) {
  const label = t(`portal.admin.polls.audience.${audience}`)
  const asked = props.audiences[audience]
  return asked === undefined ? label : `${label} (${localizedNumber(asked)})`
}

const warning = computed(() => {
  const asked = props.audiences[form.value.audience]
  if (asked === undefined || asked >= POLL_FEW_PEOPLE) return ''
  if (!asked) return t('portal.admin.polls.nobodyAsked')
  return form.value.anonymous ? t('portal.admin.polls.fewAsked', { n: asked }, asked) : ''
})
</script>

<style scoped>
.apg-pair {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  column-gap: var(--space-3);
}
@media (min-width: 640px) {
  .apg-pair {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
/* With .mk-select-chevron, which owns the arrow and the right padding: longhands only. */
.apg-select {
  width: 100%;
  padding-block: var(--space-2);
  padding-left: var(--space-3);
  background-color: var(--bg-tertiary);
  border: var(--border-width) solid var(--border);
  border-radius: var(--radius-input);
  color: var(--text-primary);
  font-size: var(--text-sm);
}
.apg-hint {
  margin: var(--space-1) 0 0;
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.apg-warning {
  margin: var(--space-2) 0 0;
  color: var(--color-warning);
  font-size: var(--text-sm);
}
</style>
