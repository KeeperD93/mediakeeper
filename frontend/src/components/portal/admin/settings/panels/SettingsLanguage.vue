<template>
  <SettingsSection
    :icon="Languages"
    :title="$t('portal.admin.settings.cat.language')"
    :description="$t('portal.admin.settings.cat.languageDesc')"
  >
    <SettingRow
      :label="$t('portal.admin.settings.defaultLanguage.title')"
      :description="$t('portal.admin.settings.defaultLanguage.desc')"
      :control-id="langId"
    >
      <select
        :id="langId"
        v-model="draft['default_language']"
        class="set-select mk-select-chevron mk-touch-mobile"
      >
        <option value="">{{ $t('portal.admin.settings.defaultLanguage.auto') }}</option>
        <option v-for="loc in AVAILABLE_LOCALES" :key="loc.code" :value="loc.code">
          {{ loc.label }}
        </option>
      </select>
    </SettingRow>
    <SettingRow
      :label="$t('settings.countryTitle')"
      :description="$t('settings.countryDesc')"
      :control-id="countryId"
    >
      <select
        :id="countryId"
        v-model="draft['country']"
        class="set-select set-select--country mk-select-chevron mk-touch-mobile"
      >
        <option v-if="!draft['country']" value="">{{ $t('settings.countryToChoose') }}</option>
        <option v-for="row in countries" :key="row.code" :value="row.code">{{ row.label }}</option>
      </select>
    </SettingRow>
  </SettingsSection>
</template>

<script setup>
import { computed, inject, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Languages } from 'lucide-vue-next'
import { AVAILABLE_LOCALES } from '@/i18n'
import { countryRows } from '@/utils/instanceCountry'
import SettingsSection from '../SettingsSection.vue'
import SettingRow from '../SettingRow.vue'

const { locale } = useI18n()
const { draft } = inject('settingsDraft')
const langId = useId()
const countryId = useId()
const countries = computed(() => countryRows(locale.value))
</script>
