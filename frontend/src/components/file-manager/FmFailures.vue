<template>
  <FmWindow
    :title="$t('fileManager.failures.title', { n: lines.length }, lines.length)"
    is-wide
    @close="failures = null"
  >
    <FmGestureLines :lines="lines" />
    <template #actions>
      <MkButton @click="failures = null">{{ $t('common.close') }}</MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import FmGestureLines from './FmGestureLines.vue'
import FmWindow from './FmWindow.vue'

const { failures } = useFileManager()
const { lines } = failures.value
</script>
