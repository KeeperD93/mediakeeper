<template>
  <div class="pt-settings-card">
    <h3 class="pt-settings-section-title">
      {{ $t('portal.settings.notifications.deviceSection') }}
    </h3>
    <p class="pt-settings-section-sub">{{ $t('portal.settings.notifications.deviceHint') }}</p>

    <p v-if="instanceReady === false" class="pt-settings-hint">
      {{ $t('portal.settings.notifications.instanceOff') }}
    </p>
    <p v-else-if="unavailable" class="pt-settings-hint">
      {{ $t(`portal.settings.notifications.${state}`) }}
    </p>

    <template v-else>
      <p class="pt-settings-hint pn-state" :class="{ 'pn-state--on': registered }">
        <component :is="registered ? BellRing : BellOff" :size="18" aria-hidden="true" />
        <span>
          {{
            registered
              ? $t('portal.settings.notifications.on')
              : $t('portal.settings.notifications.off')
          }}
        </span>
      </p>

      <div class="pn-actions">
        <button
          v-if="!registered"
          type="button"
          class="pt-settings-btn pt-settings-btn--primary"
          :disabled="busy"
          @click="turnOn"
        >
          {{ $t(`portal.settings.notifications.${enabling ? 'enabling' : 'enable'}`) }}
        </button>
        <template v-else>
          <button type="button" class="pt-settings-btn" :disabled="busy" @click="runTest">
            {{ $t('portal.settings.notifications.test') }}
          </button>
          <button type="button" class="pt-settings-btn" :disabled="busy" @click="turnOff">
            {{ $t('portal.settings.notifications.disable') }}
          </button>
        </template>
      </div>
      <p v-if="enabling" class="pt-settings-hint" role="status">
        {{ $t('portal.settings.notifications.enablingHint') }}
      </p>
      <p v-else-if="failure && !registered" class="pt-settings-hint pn-failed" role="alert">
        {{ $t(`portal.settings.notifications.enableFailed.${failure}`) }}
      </p>
    </template>

    <hr class="pn-divider" />

    <h3 class="pt-settings-section-title">
      {{ $t('portal.settings.notifications.devicesSection') }}
    </h3>
    <p class="pt-settings-section-sub">{{ $t('portal.settings.notifications.devicesHint') }}</p>

    <p v-if="!devices.length" class="pt-settings-hint">
      {{ $t('portal.settings.notifications.devicesEmpty') }}
    </p>
    <ul v-else class="pn-devices">
      <li v-for="device in devices" :key="device.id" class="pn-device">
        <span class="pn-device-text">
          <span class="pn-device-name">
            {{ device.label || $t('portal.settings.notifications.unnamed') }}
          </span>
          <span class="pn-device-since">
            {{ $t('portal.settings.notifications.deviceSince', { date: dateOf(device) }) }}
          </span>
        </span>
        <button
          type="button"
          class="pt-settings-btn pt-settings-btn--danger pn-forget"
          :disabled="busy"
          :aria-label="
            $t('portal.settings.notifications.forgetOne', {
              name: device.label || $t('portal.settings.notifications.unnamed'),
            })
          "
          @click="forgetDevice(device.id)"
        >
          {{ $t('portal.settings.notifications.forget') }}
        </button>
      </li>
    </ul>

    <hr class="pn-divider" />

    <h3 class="pt-settings-section-title">{{ $t('portal.notificationChoices.title') }}</h3>
    <p class="pt-settings-section-sub">{{ $t('portal.notificationChoices.hint') }}</p>
    <NotificationChoices :level="4" />

    <hr class="pn-divider" />

    <h3 class="pt-settings-section-title">{{ $t('portal.notificationTiming.title') }}</h3>
    <p class="pt-settings-section-sub">{{ $t('portal.notificationTiming.hint') }}</p>
    <NotificationTiming />
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { BellOff, BellRing } from 'lucide-vue-next'
import NotificationChoices from '@/components/portal/NotificationChoices.vue'
import NotificationTiming from '@/components/portal/settings/NotificationTiming.vue'
import { usePushDevice } from '@/composables/portal/usePushDevice'
import { useToast } from '@/composables/useToast'
import { NOTIFY_STATE } from '@/constants/portalOnboarding'
import { TOAST_TYPE } from '@/constants/toast'

const { t, locale } = useI18n()
const { showToast } = useToast()
const {
  state,
  registered,
  devices,
  busy,
  enabling,
  failure,
  instanceReady,
  checkInstance,
  refresh,
  enable,
  disable,
  loadDevices,
  forget,
  sendTest,
  resumeUnderWay,
} = usePushDevice()

const unavailable = computed(() =>
  [NOTIFY_STATE.INSECURE, NOTIFY_STATE.UNSUPPORTED, NOTIFY_STATE.DENIED].includes(state.value),
)

function dateOf(device) {
  const raw = device.created_at
  return raw ? new Date(raw).toLocaleDateString(locale.value) : ''
}

async function turnOn() {
  if (!(await enable())) return
  await loadDevices()
  showToast(t('portal.settings.notifications.on'), TOAST_TYPE.OK)
}

async function turnOff() {
  await disable()
  await loadDevices()
}

async function forgetDevice(deviceId) {
  await forget(deviceId)
  await refresh()
}

async function runTest() {
  const answer = await sendTest()
  const reached = answer?.reached || 0
  if (reached) {
    showToast(t('portal.settings.notifications.testSent', { n: reached }, reached), TOAST_TYPE.OK)
  } else {
    showToast(t('portal.settings.notifications.testNone'), TOAST_TYPE.ERR)
  }
  await loadDevices()
}

// Each on its own: one that fails must not leave the others unread.
function readAll(...reads) {
  const failed = err => console.error('[SettingsTabNotifications]', err)
  return Promise.all(reads.map(read => read().catch(failed)))
}

onMounted(async () => {
  const resumed = resumeUnderWay()
  await readAll(checkInstance, refresh, loadDevices)
  if (!resumed) return
  // This browser was being given its notifications back: what was read may be from before.
  await resumed.catch(() => {}) // said by the page that asked for it
  await readAll(refresh, loadDevices)
})
</script>

<style scoped>
.pn-state {
  display: flex;
  align-items: center;
  gap: var(--portal-space-2);
}
.pn-state--on {
  color: var(--portal-text-primary);
}
.pn-failed {
  color: var(--portal-color-error-light);
}
.pn-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-2);
  margin-top: var(--portal-space-3);
}
.pn-divider {
  border: none;
  border-top: 1px solid var(--portal-border-default);
  margin: var(--portal-space-5) 0 var(--portal-space-2);
}
.pn-devices {
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
.pn-device {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--portal-space-2);
  padding: var(--portal-space-2-5) var(--portal-space-3);
  border: 1px solid var(--portal-border-faint);
  border-radius: var(--portal-radius-md);
  background: var(--portal-surface-4);
}
.pn-device-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
}
.pn-device-name {
  overflow: hidden;
  color: var(--portal-text-primary);
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-medium);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pn-device-since {
  color: var(--portal-text-secondary);
  font-size: var(--portal-text-xs);
}
</style>
