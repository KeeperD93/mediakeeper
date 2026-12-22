<template>
  <li class="tvr">
    <MkAvatar
      :src="viewer.avatar_url"
      :name="viewer.display_name"
      :size="40"
      :tier="viewer.tier"
      aria-hidden="true"
    />
    <div class="tvr-main">
      <p class="tvr-name">
        {{ viewer.display_name }}
        <StaffBadge :badge="viewer.badge" />
      </p>
      <div class="tvr-progress">
        <div
          v-if="viewer.progress !== null"
          class="tvr-bar"
          role="progressbar"
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-valuenow="viewer.progress"
          :aria-valuetext="reached"
          :aria-label="t('portal.detail.viewers.progress')"
        >
          <div
            class="tvr-fill"
            :class="{ 'tvr-fill--done': viewer.progress === 100 }"
            :style="{ width: `${viewer.progress}%` }"
          />
        </div>
        <span class="tvr-reached">{{ reached }}</span>
      </div>
      <ul class="tvr-figures">
        <li v-if="viewer.completions || !viewer.imported">
          {{ counted('seen', viewer.completions) }}
        </li>
        <li v-if="viewer.imported">{{ counted('imported', viewer.imported) }}</li>
        <li>{{ counted('launched', viewer.launches) }}</li>
        <li>{{ t('portal.detail.viewers.watched', { time }) }}</li>
        <li>
          {{
            t('portal.detail.viewers.last', { date: localizedDate(viewer.last_watched_at, DAY) })
          }}
        </li>
      </ul>
    </div>
  </li>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import MkAvatar from '@/components/common/MkAvatar.vue'
import StaffBadge from '@/components/common/StaffBadge.vue'
import { localizedDate } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'
import { ticksToHours } from '@/utils/statsFormat'

const props = defineProps({
  viewer: { type: Object, required: true },
  episodesAvailable: { type: Number, default: null },
})

const DAY = { day: 'numeric', month: 'short', year: 'numeric' }

const { t } = useI18n()

const counted = (key, count) =>
  t(`portal.detail.viewers.${key}`, { n: localizedNumber(count) }, count)

// Written as Statistics writes it.
const time = computed(() => ticksToHours(props.viewer.watched_seconds * 1e7))

const reached = computed(() => {
  const { progress, episodes_seen: seen } = props.viewer
  if (seen !== null) {
    return props.episodesAvailable
      ? t('portal.detail.viewers.episodes', {
          seen: localizedNumber(seen),
          available: localizedNumber(props.episodesAvailable),
        })
      : counted('episodesUnknown', seen)
  }
  return progress === null
    ? t('portal.detail.viewers.progressUnknown')
    : localizedNumber(progress / 100, { style: 'percent' })
})
</script>

<style scoped>
.tvr {
  display: flex;
  gap: var(--portal-space-3);
  padding: var(--portal-space-3) 0;
  border-top: var(--portal-border-width) solid var(--portal-border-default);
}
.tvr:first-child {
  border-top: none;
}
.tvr-main {
  flex: 1;
  min-width: 0;
}
.tvr-name {
  margin: 0;
  font-size: var(--portal-text-base);
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
  overflow-wrap: anywhere;
}
.tvr-progress {
  display: flex;
  align-items: center;
  gap: var(--portal-space-2);
  margin: var(--portal-space-1) 0;
  font-size: var(--portal-text-xs);
}
.tvr-bar {
  flex: 1;
  height: var(--portal-space-1-5);
  border-radius: var(--portal-radius-pill);
  background: var(--portal-surface-5);
  overflow: hidden;
}
.tvr-fill {
  height: 100%;
  border-radius: inherit;
  background: var(--portal-accent-400);
}
.tvr-fill--done {
  background: var(--portal-color-success);
}
/* Bars of the same length, whatever the figure beside them. */
.tvr-reached {
  min-width: 5ch;
  text-align: end;
  font-variant-numeric: tabular-nums;
}
.tvr-figures {
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-0-5) var(--portal-space-3);
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: var(--portal-text-xs);
  line-height: var(--portal-lh-normal);
  color: var(--portal-text-body-muted);
}
</style>
