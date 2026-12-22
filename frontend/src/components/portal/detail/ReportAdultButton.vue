<template>
  <p v-if="outcome" ref="doneRef" class="rab" tabindex="-1">
    <Check :size="14" aria-hidden="true" />
    {{ t(DONE_KEYS[outcome]) }}
  </p>
  <button
    v-else-if="!media.is_adult"
    ref="buttonRef"
    type="button"
    class="rab rab--action"
    :disabled="sending"
    @click="onReport"
  >
    <Flag :size="14" aria-hidden="true" />
    {{ t('portal.detail.adultReport.action') }}
  </button>
</template>

<script setup>
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Check, Flag } from 'lucide-vue-next'
import { useAdultReport } from '@/composables/portal/useAdultReport'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { ADULT_REPORT } from '@/constants/adultMarks'
import { USER_ROLE } from '@/constants/auth'

const props = defineProps({
  media: { type: Object, required: true },
})
// The title is now hidden from whoever hides adult content (an admin's report only).
const emit = defineEmits(['confirmed'])

const { t } = useI18n()
const { profile } = usePortalAuth()
const { sending, report } = useAdultReport()

const DONE_KEYS = {
  [ADULT_REPORT.RECEIVED]: 'portal.detail.adultReport.waiting',
  [ADULT_REPORT.ALREADY_REVIEWED]: 'portal.detail.adultReport.reviewed',
  [ADULT_REPORT.CONFIRMED]: 'portal.detail.adultReport.hidden',
}
const outcome = ref(props.media.adult_reported ? ADULT_REPORT.RECEIVED : null)
const doneRef = ref(null)
const buttonRef = ref(null)

async function onReport() {
  outcome.value = await report(props.media, {
    isAdmin: profile.value?.role === USER_ROLE.ADMIN,
    canUndo: !!profile.value?.has_backoffice_access,
  })
  if (outcome.value === ADULT_REPORT.CONFIRMED) emit('confirmed')
  // The button was disabled, then maybe replaced: unless the member went elsewhere
  // meanwhile, the keyboard would be back at the top of the page.
  await nextTick()
  if (document.activeElement !== document.body) return
  const next = doneRef.value ?? buttonRef.value
  next?.focus()
}
</script>

<style scoped>
.rab {
  display: inline-flex;
  align-items: center;
  gap: var(--portal-space-1-5);
  min-height: var(--portal-touch-target);
  font-size: var(--portal-text-xs);
  color: var(--portal-text-body-muted);
}
.rab--action {
  padding: 0;
  background: none;
  border: none;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.rab:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
.rab--action:disabled {
  opacity: var(--portal-opacity-disabled);
  cursor: not-allowed;
}
@media (hover: hover) {
  .rab--action:hover:not(:disabled) {
    color: var(--portal-text-primary);
    text-decoration: underline;
  }
}
</style>
