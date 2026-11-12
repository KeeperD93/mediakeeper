<template>
  <span
    v-if="labelKey"
    class="mk-staff-badge"
    role="img"
    :aria-label="$t(labelKey)"
    :title="$t(labelKey)"
  >
    <ShieldUser class="mk-staff-badge-icon" aria-hidden="true" />
  </span>
</template>

<script setup>
import { computed } from 'vue'
import { ShieldUser } from 'lucide-vue-next'
import { STAFF_BADGE } from '@/constants/staffBadge'

const props = defineProps({
  // The API `badge` of the person; a member's is null and renders nothing.
  badge: { type: String, default: null },
})

const LABEL_KEYS = Object.freeze({ [STAFF_BADGE.ADMIN]: 'common.administrator' })

const labelKey = computed(() => LABEL_KEYS[props.badge] || '')
</script>

<style scoped>
/* Shown on admin and portal pages: the admin look is the base, the portal one
   applies outside the admin pages (the router marks those with html.mk-admin-section).
   Sized on the text of the pseudo it follows. */
.mk-staff-badge {
  display: inline-flex;
  flex-shrink: 0;
  vertical-align: middle;
  color: var(--color-premium);
}
html:not(.mk-admin-section) .mk-staff-badge {
  color: var(--portal-color-premium);
}
.mk-staff-badge-icon {
  width: 1em;
  height: 1em;
}
</style>
