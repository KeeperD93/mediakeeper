<template>
  <section class="trash-settings" :aria-labelledby="titleId">
    <h2 :id="titleId" class="trash-settings-title">{{ $t('duplicates.trash.settingsTitle') }}</h2>
    <p class="rules-desc">{{ $t('duplicates.trash.settingsHint') }}</p>
    <!-- A label: the whole line is the target of a finger, not the switch alone. -->
    <label class="trash-setting">
      <MkToggle
        :model-value="settings.on"
        :aria-label="$t('duplicates.trash.enable')"
        @update:model-value="on => emit('save', { on, days: settings.days })"
      />
      {{ $t('duplicates.trash.enable') }}
    </label>
    <div class="trash-setting">
      <label :for="daysId">{{ $t('duplicates.trash.days', { max: TRASH_DAYS_MAX }) }}</label>
      <input
        :id="daysId"
        v-model="typed"
        class="rule-input trash-days"
        type="number"
        inputmode="numeric"
        min="1"
        :max="TRASH_DAYS_MAX"
        @change="saveDays"
      />
    </div>
  </section>
</template>

<script setup>
import { ref, useId, watch } from 'vue'
import MkToggle from '@/components/common/MkToggle.vue'
import { TRASH_DAYS_MAX } from '@/constants/duplicateTrash'

const props = defineProps({ settings: { type: Object, required: true } })
const emit = defineEmits(['save'])

const titleId = useId()
const daysId = useId()
const typed = ref(props.settings.days)
watch(
  () => props.settings,
  ({ days }) => (typed.value = days),
)

function saveDays() {
  const days = Number(typed.value)
  const makesSense = Number.isInteger(days) && days >= 1 && days <= TRASH_DAYS_MAX
  if (makesSense && days !== props.settings.days) emit('save', { on: props.settings.on, days })
  else typed.value = props.settings.days
}
</script>
