<template>
  <div v-if="notices.length" class="pt-setup" role="status">
    <div v-for="notice in notices" :key="notice.textKey" class="pt-setup-notice">
      <Info :size="18" class="pt-setup-icon" aria-hidden="true" />
      <p class="pt-setup-text">{{ $t(notice.textKey) }}</p>
      <router-link v-if="notice.to" :to="notice.to" class="pt-setup-link">
        {{ $t(notice.openKey) }}
      </router-link>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { Info } from 'lucide-vue-next'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { usePortalSetup } from '@/composables/portal/usePortalSetup'
import { USER_ROLE } from '@/constants/auth'
import { PORTAL_SETUP_STEPS } from '@/constants/portalSetup'

const { profile, refreshAuth } = usePortalAuth()
const { missing } = usePortalSetup()

const notices = computed(() =>
  profile.value?.role === USER_ROLE.ADMIN
    ? missing.value.map(name => PORTAL_SETUP_STEPS[name])
    : missing.value.map(() => ({ textKey: 'portal.setup.catalogSoon' })),
)

// Given since the account was read: the notice leaves on the next visit of the page.
onMounted(() => {
  if (missing.value.length) refreshAuth()
})
</script>

<style scoped>
.pt-setup {
  display: grid;
  gap: var(--portal-space-3);
  margin: var(--portal-space-4) 4% 0;
}
.pt-setup-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--portal-space-2) var(--portal-space-3);
  padding: var(--portal-space-3) var(--portal-space-4);
  background: rgb(var(--portal-color-warning-rgb), 0.12);
  border: 1px solid rgb(var(--portal-color-warning-rgb), 0.3);
  border-radius: var(--portal-radius-lg);
}
.pt-setup-icon {
  flex: none;
  color: var(--portal-color-warning);
}
.pt-setup-text {
  flex: 1 1 60%;
  min-width: 0;
  margin: 0;
  font-size: var(--portal-text-sm);
  line-height: 1.5;
  color: var(--portal-text-primary);
}
.pt-setup-link {
  display: inline-flex;
  align-items: center;
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-4);
  border-radius: var(--portal-radius-btn);
  background: var(--portal-surface-5);
  color: var(--portal-text-primary);
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-bold);
  text-decoration: none;
}
@media (hover: hover) {
  .pt-setup-link:hover {
    background: var(--portal-surface-4);
  }
}
</style>
