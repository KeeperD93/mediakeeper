<template>
  <RuUserBadge v-if="label" variant="muted">
    {{ $t(`requestsAdmin.users.labels.${label}`) }}
  </RuUserBadge>
</template>

<script setup>
import { computed } from 'vue'
import { ACCOUNT_STATE_LABEL } from '@/constants/portalAdminUsers'
import RuUserBadge from './RuUserBadge.vue'

/** What to know of an account before touching its Emby link: ``{ state }``. */
const props = defineProps({
  account: { type: Object, required: true },
})

const label = computed(() => ACCOUNT_STATE_LABEL[props.account.state])
</script>
