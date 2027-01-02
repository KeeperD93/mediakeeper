<template>
  <div
    class="mm-overlay"
    :class="{ show: showConfigPanel }"
    :inert="!showConfigPanel"
    @click.self="showConfigPanel = false"
  >
    <div
      ref="configPanelRef"
      class="mm-config-modal"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      tabindex="-1"
    >
      <div class="mm-config-sidebar">
        <div :id="titleId" class="mm-config-sidebar-title">
          <Settings :size="14" />
          {{ $t('mediaManager.configTitle') }}
        </div>
        <button
          v-for="tab in configTabs"
          :key="tab.id"
          class="mm-config-tab"
          :class="{ active: configTab === tab.id, 'mm-tab-saved': savedTab === tab.id }"
          @click="configTab = tab.id"
        >
          <component :is="tab.icon" :size="13" />
          {{ tab.label }}
        </button>
      </div>
      <div class="mm-config-content">
        <div class="mm-config-header">
          <span>{{ configTabs.find(t => t.id === configTab)?.label }}</span>
          <button
            class="mm-btn-sm mm-close-btn"
            type="button"
            :aria-label="$t('common.close')"
            @click="showConfigPanel = false"
          >
            <X :size="14" />
          </button>
        </div>

        <!-- Opened anew each time, on the settings of the moment. -->
        <MMNamingPanel
          v-if="showConfigPanel && configTab === 'naming'"
          :saved="savedTab === 'naming'"
          @saved="onNamingSaved"
        />

        <MMAnomalyPanel
          v-if="configTab === 'anomaly'"
          v-model:anomaly-draft="anomalyDraft"
          :saved="savedTab === 'anomaly'"
          @save="saveAnomalyConfig"
        />

        <MMLangPanel
          v-if="configTab === 'lang'"
          v-model:tmdb-lang-draft="tmdbLangDraft"
          :saved="savedTab === 'lang'"
          @save="saveTmdbLang"
        />

        <MMReleaseTagsPanel v-if="configTab === 'releaseTags'" />
        <MMCsvPanel v-if="configTab === 'csv'" />
        <MMDupesPanel v-if="configTab === 'dupes'" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMediaManager } from '@/composables/useMediaManager'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { useFocusTrap } from '@/composables/useFocusTrap'
import MMReleaseTagsPanel from './MMReleaseTagsPanel.vue'
import MMCsvPanel from './MMCsvPanel.vue'
import MMDupesPanel from './MMDupesPanel.vue'
import MMNamingPanel from './MMConfigPanels/MMNamingPanel.vue'
import MMAnomalyPanel from './MMConfigPanels/MMAnomalyPanel.vue'
import MMLangPanel from './MMConfigPanels/MMLangPanel.vue'
import { CircleCheck, Code2, Copy, FileDown, Languages, Settings, Tags, X } from 'lucide-vue-next'

const { t } = useI18n()
const { showToast } = useToast()

const { anomalyRules, titleLang, saveAnomalyRules, saveNaming } = useMediaManager()

const showConfigPanel = defineModel('showConfigPanel', { type: Boolean, default: false })
const configPanelRef = ref(null)
const titleId = useId()
useFocusTrap({
  active: computed(() => showConfigPanel.value),
  containerRef: configPanelRef,
  onEscape: () => (showConfigPanel.value = false),
})
const configTab = ref('naming')
const configTabs = [
  { id: 'naming', label: t('fileManager.model.window'), icon: Code2 },
  { id: 'anomaly', label: t('mediaManager.anomalyRulesLabel'), icon: CircleCheck },
  { id: 'lang', label: t('mediaManager.tmdbLangLabel'), icon: Languages },
  { id: 'releaseTags', label: t('mediaManager.releaseTagsTab'), icon: Tags },
  { id: 'csv', label: t('mediaManager.csvTab'), icon: FileDown },
  { id: 'dupes', label: t('mediaManager.crossCatDupesTab'), icon: Copy },
]

const savedTab = ref(null)
function _flashSaved(tab) {
  savedTab.value = tab
  setTimeout(() => {
    savedTab.value = null
  }, 1800)
}

const tmdbLangDraft = ref(titleLang.value)
const anomalyDraft = ref({})

function openConfigPanel(tab = 'naming') {
  configTab.value = tab
  anomalyDraft.value = { ...anomalyRules.value }
  tmdbLangDraft.value = titleLang.value
  showConfigPanel.value = true
}

defineExpose({ openConfigPanel })

function onNamingSaved() {
  showToast(t('mediaManager.namingSaved'), TOAST_TYPE.OK)
  _flashSaved('naming')
}
function saveAnomalyConfig() {
  saveAnomalyRules({ ...anomalyDraft.value })
  showToast(t('mediaManager.anomalyRulesSaved'), TOAST_TYPE.OK)
  _flashSaved('anomaly')
}
async function saveTmdbLang() {
  if (!(await saveNaming({ language: tmdbLangDraft.value }))) return
  showToast(t('mediaManager.tmdbLangSaved'), TOAST_TYPE.OK)
  _flashSaved('lang')
}
</script>
