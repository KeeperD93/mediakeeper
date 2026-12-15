<template>
  <div class="set-page">
    <SettingsSection
      class="set-block"
      :icon="Bell"
      :title="$t('portal.admin.push.cat')"
      :description="$t('portal.admin.push.catDesc')"
    >
      <SettingRow
        :label="$t('portal.admin.push.enabled.title')"
        :description="$t('portal.admin.push.enabled.desc')"
      >
        <MkToggle
          :model-value="draft['push.enabled']"
          :aria-label="$t('portal.admin.push.enabled.title')"
          @update:model-value="v => (draft['push.enabled'] = v)"
        />
      </SettingRow>

      <SettingRow
        :label="$t('portal.admin.push.subject.title')"
        :description="$t('portal.admin.push.subject.desc')"
        :control-id="subjectId"
      >
        <input
          :id="subjectId"
          v-model="draft['push.subject']"
          class="set-input apn-contact"
          type="text"
          inputmode="email"
          :placeholder="$t('portal.admin.push.subject.placeholder')"
        />
      </SettingRow>
    </SettingsSection>

    <SettingsSection
      class="set-block"
      :icon="Activity"
      :title="$t('portal.admin.push.state')"
      :description="$t('portal.admin.push.stateDesc')"
    >
      <SettingRow
        :label="$t('portal.admin.push.keys')"
        :description="$t('portal.admin.push.keysDesc')"
      >
        <span class="apn-value" :class="toneOf(status?.keys_ready)">
          {{
            status?.keys_ready
              ? $t('portal.admin.push.keysPresent')
              : $t('portal.admin.push.keysAbsent')
          }}
        </span>
      </SettingRow>

      <SettingRow
        :label="$t('portal.admin.push.contact')"
        :description="$t('portal.admin.push.contactDesc')"
      >
        <span class="apn-value" :class="toneOf(status?.contact_ready)">
          {{
            status?.contact_ready
              ? $t('portal.admin.push.contactPresent')
              : $t('portal.admin.push.contactAbsent')
          }}
        </span>
      </SettingRow>

      <SettingRow
        :label="$t('portal.admin.push.devices')"
        :description="$t('portal.admin.push.devicesDesc')"
      >
        <span class="apn-value">{{ status?.devices ?? '—' }}</span>
      </SettingRow>

      <SettingRow
        :label="$t('portal.admin.push.lastError')"
        :description="$t('portal.admin.push.lastErrorDesc')"
      >
        <span class="apn-value" :class="{ 'apn-value--bad': lastError }">
          {{ lastError || $t('portal.admin.push.noError') }}
        </span>
      </SettingRow>
    </SettingsSection>

    <SettingsSaveBar
      :dirty="dirty"
      :saving="saving"
      :invalid="invalid"
      @save="onSave"
      @reset="reset"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Activity, Bell } from 'lucide-vue-next'
import MkToggle from '@/components/common/MkToggle.vue'
import { usePushAdmin } from '@/composables/portal/usePushAdmin'
import { useSettingsDraft } from '@/composables/portal/useSettingsDraft'
import SettingRow from './settings/SettingRow.vue'
import SettingsSaveBar from './settings/SettingsSaveBar.vue'
import SettingsSection from './settings/SettingsSection.vue'
import '@/assets/styles/portal/admin-settings.css'

const { locale } = useI18n()
const subjectId = useId()

// Its own draft: this tab is mounted on its own, and the save bar must speak of
// what is on screen here. Only changed keys are sent, so the two tabs of the
// Configuration screen never overwrite one another.
const { draft, dirty, saving, invalid, load, save, reset } = useSettingsDraft()

const { status, loadStatus } = usePushAdmin()

const lastError = computed(() => {
  const raw = status.value?.last_error_at
  return raw ? new Date(raw).toLocaleString(locale.value) : ''
})

function toneOf(ready) {
  return ready ? 'apn-value--good' : 'apn-value--bad'
}

async function onSave() {
  await save()
  // A contact just filled in is what makes the chain ready: read it back.
  await loadStatus()
}

onMounted(async () => {
  await load()
  await loadStatus()
})
</script>

<style scoped>
.apn-contact {
  width: min(100%, 260px);
  /* A finger's target on a phone; the screen's other fields keep their height. */
  min-height: 44px;
  text-align: left;
}
@media (min-width: 768px) {
  .apn-contact {
    min-height: 0;
  }
}
.apn-value {
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  color: var(--text-primary);
}
.apn-value--good {
  color: var(--color-success);
}
.apn-value--bad {
  color: var(--color-warning);
}
</style>
