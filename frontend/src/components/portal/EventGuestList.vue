<template>
  <div class="pt-evd-invitees">
    <div
      v-for="inv in event.invitations"
      :key="inv.id"
      class="pt-evd-invitee"
      :class="`pt-evd-invitee--${inv.status}`"
    >
      <span class="pt-evd-invitee-name">
        {{ inv.username }}
        <StaffBadge :badge="inv.badge || null" />
      </span>
      <span class="pt-evd-invitee-status">
        {{ $t(`portal.mkEvents.detail.status.${inv.status}`) }}
      </span>
      <button
        v-if="isRemovable(inv)"
        type="button"
        class="pt-evd-invitee-x"
        :title="$t('portal.mkEvents.detail.removeMember')"
        :aria-label="`${$t('portal.mkEvents.detail.removeMember')} — ${inv.username}`"
        @click="$emit('remove', inv.user_id)"
      >
        ×
      </button>
    </div>
  </div>
</template>

<script setup>
// Who is invited to a movie night, and where each one stands. Its styles come with the
// window it belongs to (event-detail-modal.css).
import StaffBadge from '@/components/common/StaffBadge.vue'
import { INVITATION_STATUS } from '@/constants/events'

const props = defineProps({
  event: { type: Object, required: true },
  canManage: { type: Boolean, default: false },
})
defineEmits(['remove'])

const isRemovable = inv =>
  props.canManage &&
  inv.user_id !== props.event.creator_user_id &&
  inv.status === INVITATION_STATUS.ACCEPTED
</script>
