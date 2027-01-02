<template>
  <FmWindow :title="$t('fileManager.sheet.title')" @close="sheet.closeSheet">
    <p v-if="warning" class="fm-sheet-warning" role="alert">{{ warning }}</p>
    <MMFileSheet :file="file" :data="data" :parsed="parsed" />
    <MkSpinner v-if="isReading" size="sm" />
    <p v-if="failure" class="fm-sheet-warning" role="alert">{{ failure }}</p>
    <template #actions>
      <MkButton
        variant="ghost"
        icon="chevron-left"
        :disabled="rank < 1"
        @click="sheet.tellBeside(-1)"
      >
        {{ $t('fileManager.sheet.previous') }}
      </MkButton>
      <MkButton
        variant="ghost"
        :disabled="rank < 0 || rank >= total - 1"
        @click="sheet.tellBeside(1)"
      >
        {{ $t('fileManager.sheet.next') }}
      </MkButton>
      <MkButton @click="sheet.closeSheet">{{ $t('common.close') }}</MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import MMFileSheet from '@/components/media-manager/MMFileSheet.vue'
import { useSideKeys } from '@/composables/file-manager/useSideKeys'
import { _parseFileName } from '@/composables/mediaManagerHelpers'
import FmWindow from './FmWindow.vue'

const props = defineProps({
  sheet: { type: Object, required: true },
  total: { type: Number, required: true },
})
const { t } = useI18n()
const { told: file, data, failure, isReading, rank } = props.sheet
useSideKeys(props.sheet.tellBeside)
const parsed = computed(() => _parseFileName(file.value.name))

/** What does not go with the name: a release said to be in several languages often holds one. */
const warning = computed(() => {
  const tracks = data.value?.audio_tracks
  if (!tracks) return ''
  if (!tracks.length) return t('fileManager.sheet.silent')
  const spoken = tracks.filter(one => !one.is_commentary)
  const languages = new Set(spoken.map(one => one.language_code))
  const isSaid = /\bmulti\b/i.test(file.value.name.replaceAll('_', ' '))
  // Two tracks that do not say their language may well be two languages.
  const isTold =
    spoken.length < 2 || spoken.every(one => one.language_code && one.language_code !== 'und')
  return isSaid && isTold && languages.size < 2 ? t('fileManager.sheet.notMulti') : ''
})
</script>

<style scoped>
.fm-sheet-warning {
  margin: 0 0 var(--space-3);
  color: var(--color-warning);
}
</style>
