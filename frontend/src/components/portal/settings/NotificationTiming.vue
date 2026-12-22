<template>
  <p v-if="loading" class="nti-note" role="status">{{ $t('common.loading') }}</p>
  <p v-else-if="failed" class="nti-note" role="alert">
    {{ $t('portal.notificationTiming.loadFailed') }}
    <button type="button" class="nti-retry" @click="load">{{ $t('common.retry') }}</button>
  </p>
  <div v-else class="nti">
    <div role="group" :aria-labelledby="`${uid}-quiet`">
      <label class="pt-settings-toggle">
        <input
          type="checkbox"
          :checked="timing.quiet_enabled"
          @change="turn('quiet_enabled', $event.target.checked)"
        />
        <span class="pt-settings-toggle-text">
          <span :id="`${uid}-quiet`" class="pt-settings-toggle-label">
            {{ $t('portal.notificationTiming.quiet') }}
          </span>
          <span class="nti-note">{{ $t('portal.notificationTiming.quietHint') }}</span>
        </span>
      </label>
      <div v-if="timing.quiet_enabled" class="nti-hours">
        <label v-for="hour in QUIET_HOURS" :key="hour.field" class="nti-hour">
          {{ $t(hour.label) }}
          <input
            type="time"
            required
            class="nti-input"
            :value="timing[hour.field]"
            :aria-invalid="clash ? 'true' : null"
            @change="pick(hour.field, $event.target)"
          />
        </label>
        <p v-if="clash" class="nti-note nti-clash" role="alert">
          {{ $t('portal.notificationTiming.quietClash') }}
        </p>
      </div>
    </div>

    <div role="group" :aria-labelledby="`${uid}-summary`">
      <label class="pt-settings-toggle">
        <input
          type="checkbox"
          :checked="timing.summary_enabled"
          @change="turn('summary_enabled', $event.target.checked)"
        />
        <span class="pt-settings-toggle-text">
          <span :id="`${uid}-summary`" class="pt-settings-toggle-label">
            {{ $t('portal.notificationTiming.summary') }}
          </span>
          <span class="nti-note">{{ $t('portal.notificationTiming.summaryHint') }}</span>
        </span>
      </label>
      <div v-if="timing.summary_enabled" class="nti-hours">
        <label class="nti-hour">
          {{ $t('portal.notificationTiming.summaryAt') }}
          <input
            type="time"
            required
            class="nti-input"
            :value="timing.summary_at"
            @change="pick('summary_at', $event.target)"
          />
        </label>
        <p v-if="summaryWaits" class="nti-note" role="status">
          {{ $t('portal.notificationTiming.summaryWaits', { time: shown(timing.quiet_until) }) }}
        </p>
      </div>
    </div>

    <p class="nti-note">{{ $t('portal.notificationTiming.crossing') }}</p>
    <p class="nti-note">
      {{ $t('portal.notificationTiming.zone', { zone: timing.timezone.replaceAll('_', ' ') }) }}
    </p>
  </div>
</template>

<script setup>
// When the phones of a member are told: a switch and two hours for the night, a switch and
// one hour for the summary. Only in the settings: nobody sets hours at their first sign-in.
import { onMounted, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { useNotificationTiming } from '@/composables/portal/useNotificationTiming'

const QUIET_HOURS = [
  { field: 'quiet_from', label: 'portal.notificationTiming.quietFrom' },
  { field: 'quiet_until', label: 'portal.notificationTiming.quietUntil' },
]

const { locale } = useI18n()
const { timing, loading, failed, clash, summaryWaits, load, turn, pickHour } =
  useNotificationTiming()
const uid = useId()

function pick(field, input) {
  // Emptied, the field says no hour at all: the one it had comes back.
  if (input.value) pickHour(field, input.value)
  else input.value = timing.value[field]
}

/** An hour as the time fields write it for this reader. */
function shown(hour) {
  const [hours, minutes] = hour.split(':')
  return new Date(2000, 0, 1, hours, minutes).toLocaleTimeString(locale.value, {
    hour: '2-digit',
    minute: '2-digit',
  })
}

onMounted(load)
</script>

<style scoped>
.nti {
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-3);
}
.nti-hours {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--portal-space-2) var(--portal-space-3);
  padding: var(--portal-space-3) var(--portal-space-1) var(--portal-space-1);
}
.nti-hour {
  display: inline-flex;
  align-items: center;
  gap: var(--portal-space-1-5);
  color: var(--portal-text-body);
  font-size: var(--portal-text-sm);
}
.nti-input {
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-2);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-md);
  background: var(--portal-surface-1);
  color: var(--portal-text-primary);
  font: inherit;
  font-size: var(--portal-text-base);
}
/* Under 16px, an iPhone zooms the page in as the field is touched. */
@supports (-webkit-touch-callout: none) {
  .nti-input {
    font-size: var(--portal-text-md);
  }
}
.nti-input[aria-invalid] {
  border-color: var(--portal-color-error);
}
.nti-note {
  margin: 0;
  color: var(--portal-text-secondary);
  font-size: var(--portal-text-xs);
  line-height: var(--portal-lh-relaxed);
}
.nti-hours > .nti-note {
  flex-basis: 100%;
}
.nti-note.nti-clash {
  color: var(--portal-text-primary);
}
.nti-retry {
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-2);
  border: none;
  background: transparent;
  color: var(--portal-accent-light);
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}
.nti-input:focus-visible,
.nti-retry:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
</style>
