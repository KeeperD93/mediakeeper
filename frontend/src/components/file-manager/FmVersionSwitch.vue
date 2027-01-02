<template>
  <MkButton variant="ghost" size="sm" @click="openVersion(other)">
    {{ $t(isNew ? 'fileManager.version.openClassic' : 'fileManager.version.openNew') }}
  </MkButton>
</template>

<script setup>
import { computed } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManagerVersion } from '@/composables/file-manager/useFileManagerVersion'
import { FILE_MANAGER_VERSION } from '@/constants/fileManager'

const { version, openVersion } = useFileManagerVersion()
const isNew = computed(() => version.value === FILE_MANAGER_VERSION.NEW)
const other = computed(() =>
  isNew.value ? FILE_MANAGER_VERSION.CLASSIC : FILE_MANAGER_VERSION.NEW,
)
</script>
