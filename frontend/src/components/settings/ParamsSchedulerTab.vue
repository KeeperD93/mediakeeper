<template>
  <div class="params-scheduler-tab">
    <h2 class="params-title">{{ $t('scheduler.title') }}</h2>
    <p class="params-desc">{{ $t('scheduler.desc') }}</p>

    <SchedulerEmbyNotice :reason="embyReason" />

    <SchedulerTaskList
      :sched-tasks="schedTasks"
      :sched-loading="schedLoading"
      :sched-edit-values="schedEditValues"
      :interval-to-amount="intervalToAmount"
      :format-seconds="formatSeconds"
      :format-run-date="formatRunDate"
      :sched-status-dot="schedStatusDot"
      :sched-is-dirty="schedIsDirty"
      :sched-toggle="schedToggle"
      :sched-save-interval="schedSaveInterval"
      :sched-reset="schedReset"
      :sched-run-now="schedRunNow"
      :sched-on-amount-change="schedOnAmountChange"
      :sched-on-unit-change="schedOnUnitChange"
    />

    <SchedulerCacheList
      :sched-caches="schedCaches"
      :sched-caches-loading="schedCachesLoading"
      :sched-clear-cache="schedClearCache"
    />
  </div>
</template>

<script setup>
import { onActivated, onDeactivated, onUnmounted } from 'vue'
import { useEmbyOutage } from '@/composables/useEmbyOutage'
import { useParamsScheduler } from '@/composables/useParamsScheduler'
import SchedulerEmbyNotice from '@/components/settings/SchedulerEmbyNotice.vue'
import SchedulerTaskList from '@/components/settings/SchedulerTaskList.vue'
import SchedulerCacheList from '@/components/settings/SchedulerCacheList.vue'

const {
  schedTasks,
  schedCaches,
  schedLoading,
  schedCachesLoading,
  schedEditValues,
  intervalToAmount,
  formatSeconds,
  formatRunDate,
  schedStatusDot,
  schedIsDirty,
  resumePolling,
  stopPolling,
  schedToggle,
  schedSaveInterval,
  schedReset,
  schedRunNow,
  schedClearCache,
  schedOnAmountChange,
  schedOnUnitChange,
} = useParamsScheduler()

const { reason: embyReason, start: followEmby, stop: leaveEmby } = useEmbyOutage()

// The tab lives in SettingsView's KeepAlive: onActivated also runs on the first mount. Followed
// from here and not from the notice: that hook, in a child of a tab loaded apart, misses it.
onActivated(resumePolling)
onActivated(followEmby)
for (const left of [onDeactivated, onUnmounted]) {
  left(stopPolling)
  left(leaveEmby)
}
</script>
