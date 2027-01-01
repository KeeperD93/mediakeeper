<template>
  <div v-if="wz.notify.on" class="wz-note wz-note--ok" role="status">
    <BellRing :size="18" aria-hidden="true" />
    <p>{{ $t('portal.wizard.notifications.enabled') }}</p>
  </div>
  <div v-else-if="wz.notify.impossible" class="wz-note">
    <Info :size="18" aria-hidden="true" />
    <p>{{ $t(`portal.wizard.notifications.${wz.notify.state}`) }}</p>
  </div>
  <template v-else>
    <p v-if="denied" class="wz-where">{{ $t('portal.wizard.notifications.denied') }}</p>
    <button
      v-else
      type="button"
      class="wz-ghost wz-ask"
      :disabled="wz.notify.enabling"
      @click="ask"
    >
      <Bell :size="16" aria-hidden="true" />
      {{ $t(`portal.wizard.notifications.${wz.notify.enabling ? 'enabling' : 'enable'}`) }}
    </button>
    <p v-if="wz.notify.enabling" class="wz-msg wz-msg--info" role="status">
      {{ $t('portal.wizard.notifications.enablingHint') }}
    </p>
    <p v-else-if="wz.notify.failure" class="wz-msg wz-msg--err" role="alert">
      {{ $t(`portal.wizard.notifications.failed.${wz.notify.failure}`) }}
    </p>

    <div v-if="wz.notify.confirm && !wz.notify.enabling" class="wz-note wz-note--warn wz-confirm">
      <BellOff :size="18" aria-hidden="true" />
      <div>
        <p
          ref="confirmTitleRef"
          class="wz-confirm-t"
          tabindex="-1"
          :aria-describedby="confirmTextId"
        >
          {{ $t('portal.wizard.notifications.confirmTitle') }}
        </p>
        <p :id="confirmTextId">{{ $t('portal.wizard.notifications.confirmText') }}</p>
        <div class="wz-confirm-actions">
          <button v-if="!denied" type="button" class="wz-ghost" @click="ask">
            {{ $t('portal.wizard.notifications.retry') }}
          </button>
          <button type="button" class="wz-ghost" @click="wz.leaveNotifications()">
            {{ $t('portal.wizard.notifications.continueWithout') }}
          </button>
        </div>
      </div>
    </div>
  </template>

  <section :aria-labelledby="choicesId">
    <h2 :id="choicesId" class="wz-ft">{{ $t('portal.notificationChoices.title') }}</h2>
    <p class="wz-fd wz-choices-hint">{{ $t('portal.notificationChoices.hint') }}</p>
    <NotificationChoices :level="3" />
  </section>

  <p class="wz-where">{{ $t('portal.wizard.notifications.changeLater') }}</p>
</template>

<script setup>
import { computed, inject, nextTick, ref, useId, watch } from 'vue'
import { Bell, BellOff, BellRing, Info } from 'lucide-vue-next'
import { ONBOARDING_WIZARD_KEY } from '@/composables/portal/useOnboardingWizard'
import { NOTIFY_STATE } from '@/constants/portalOnboarding'
import NotificationChoices from '../NotificationChoices.vue'

const wz = inject(ONBOARDING_WIZARD_KEY)
const confirmTitleRef = ref(null)
const confirmTextId = useId()
const choicesId = useId()
const denied = computed(() => wz.notify.state === NOTIFY_STATE.DENIED)

const ask = () => wz.notify.ask()

// « Are you sure? » takes the focus, its reason as description, so both are read before
// anything else (and only once: no alert role on top).
watch(
  () => wz.notify.confirm,
  shown => {
    if (shown) nextTick(() => confirmTitleRef.value?.focus())
  },
)
</script>
