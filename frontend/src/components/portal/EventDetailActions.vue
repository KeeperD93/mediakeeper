<template>
  <footer class="pt-evd-footer">
    <button type="button" class="pt-evd-btn pt-evd-btn--ghost" @click="$emit('close')">
      {{ $t('common.close') }}
    </button>

    <!-- Enter the cinema room: shown to accepted members from
         T-15 minutes onward, regardless of creator/invitee role. -->
    <button
      v-if="roomOpen && (accepted || canManage)"
      type="button"
      class="pt-evd-btn pt-evd-btn--cinema"
      @click="$emit('enter')"
    >
      🎬 {{ $t('portal.mkEvents.detail.enterRoom') }}
    </button>

    <button
      v-if="canManage"
      type="button"
      class="pt-evd-btn pt-evd-btn--danger"
      @click="$emit('cancel')"
    >
      {{ $t('portal.mkEvents.detail.cancel') }}
    </button>
    <!-- A guest the host removed has no answer to give: any would be refused. -->
    <template v-else-if="!removed">
      <button
        type="button"
        class="pt-evd-btn pt-evd-btn--ghost"
        @click="$emit('respond', 'decline')"
      >
        {{ $t(`portal.mkEvents.detail.${accepted ? 'unsubscribe' : 'decline'}`) }}
      </button>
      <!-- Accept is hidden once the event is past its cutoff: the
           backend refuses it with ``event_ended`` anyway, the decline
           path stays open so the user can tidy up. A full event keeps
           the button, disabled and labelled "Complet", so the viewer
           understands why the action is gone. -->
      <button
        v-if="!accepted && !event.is_terminated"
        type="button"
        class="pt-evd-btn pt-evd-btn--primary"
        :disabled="event.is_full"
        @click="$emit('respond', 'accept')"
      >
        {{ $t(`portal.mkEvents.detail.${event.is_full ? 'full' : 'accept'}`) }}
      </button>
    </template>
  </footer>
</template>

<script setup>
// What the reader of a movie night can do about it. Its styles come with the window it
// belongs to (event-detail-modal.css).
defineProps({
  event: { type: Object, required: true },
  canManage: { type: Boolean, default: false },
  accepted: { type: Boolean, default: false },
  removed: { type: Boolean, default: false },
  roomOpen: { type: Boolean, default: false },
})
defineEmits(['close', 'enter', 'cancel', 'respond'])
</script>
