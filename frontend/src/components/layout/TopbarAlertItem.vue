<template>
  <div
    class="tb-notif-item"
    :class="{ unread: !seen, 'tb-notif-item--chat': alert.kind === TOPBAR_ALERT.CHAT_REPORT }"
  >
    <div class="tb-notif-content">
      <p class="tb-notif-text">
        <template v-if="alert.kind === TOPBAR_ALERT.CHAT_REPORT">
          <span class="tb-notif-pill">{{ t('requestsAdmin.chatReport.pill') }}</span>
          {{ t('requestsAdmin.chatReport.reportedMessage', { message: alert.name }) }}
        </template>
        <template v-else-if="queue">
          <span class="tb-notif-pill">{{ t(queue.pillKey) }}</span>
          {{ queueText }}
        </template>
        <template v-else>{{ alert.name }}</template>
      </p>
      <p v-if="alert.author_name || dateLabel" class="tb-notif-date">
        <template v-if="alert.author_name">— {{ alert.author_name }} · {{ dateLabel }}</template>
        <template v-else>{{ dateLabel }}</template>
      </p>
      <div v-if="alert.kind === TOPBAR_ALERT.CHAT_REPORT" class="tb-notif-actions">
        <button type="button" class="tb-notif-act" @click.stop="emit('dismiss')">
          {{ t('requestsAdmin.chatReport.dismiss') }}
        </button>
        <button
          v-if="!alert.message_deleted"
          type="button"
          class="tb-notif-act tb-notif-act--danger"
          @click.stop="emit('delete')"
        >
          {{ t('requestsAdmin.chatReport.delete') }}
        </button>
      </div>
      <div v-else-if="queue" class="tb-notif-actions">
        <button type="button" class="tb-notif-act" @click.stop="emit('open', queue)">
          {{ t(queue.openKey) }}
        </button>
      </div>
    </div>
    <span v-if="!seen" class="tb-notif-dot" />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ADULT_MARKS_REVIEW_EVENT, ADULT_MARKS_TAB } from '@/constants/adultMarks'
import { PORTAL_SETUP_STEPS } from '@/constants/portalSetup'
import { TOPBAR_ALERT } from '@/constants/topbarAlerts'

const props = defineProps({
  alert: { type: Object, required: true },
  seen: { type: Boolean, default: false },
  dateLabel: { type: String, default: '' },
})
const emit = defineEmits(['dismiss', 'delete', 'open'])

const { t } = useI18n()

// Lines that lead to a queue the admin works through on its own screen.
const QUEUES = {
  [TOPBAR_ALERT.FEEDBACK_PENDING]: {
    pillKey: 'feedback.moderation.pill',
    openKey: 'feedback.moderation.open',
    to: '/feedback',
  },
  [TOPBAR_ALERT.ADULT_MARKS_PENDING]: {
    pillKey: 'portal.admin.adultMarks.pill',
    textKey: 'portal.admin.adultMarks.waiting',
    openKey: 'portal.admin.adultMarks.review',
    to: { path: '/admin/portal', query: { tab: ADULT_MARKS_TAB } },
    refreshEvent: ADULT_MARKS_REVIEW_EVENT,
  },
}
const queue = computed(() =>
  props.alert.kind === TOPBAR_ALERT.SETUP_MISSING
    ? { pillKey: 'topbar.setupPill', ...PORTAL_SETUP_STEPS[props.alert.step] }
    : QUEUES[props.alert.kind],
)
const queueText = computed(() => {
  const { alert } = props
  const { textKey } = queue.value
  if (!textKey) return alert.name
  return alert.count ? t(textKey, { n: alert.count }, alert.count) : t(textKey)
})
</script>
