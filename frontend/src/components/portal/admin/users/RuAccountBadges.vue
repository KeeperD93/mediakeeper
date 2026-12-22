<template>
  <span v-if="account.administrator || label" class="ru-account-badges">
    <RuUserBadge v-if="account.administrator" variant="premium">
      {{ $t('requestsAdmin.users.filters.role.admin') }}
    </RuUserBadge>
    <RuUserBadge v-if="label" variant="muted">
      {{ $t(`requestsAdmin.users.labels.${label}`) }}
    </RuUserBadge>
  </span>
</template>

<script setup>
import { computed } from 'vue'
import { ACCOUNT_STATE_LABEL } from '@/constants/portalAdminUsers'
import RuUserBadge from './RuUserBadge.vue'

/** What to know of an account before touching its Emby link: ``{ administrator, state }``. */
const props = defineProps({
  account: { type: Object, required: true },
})

const label = computed(() => ACCOUNT_STATE_LABEL[props.account.state])
</script>
