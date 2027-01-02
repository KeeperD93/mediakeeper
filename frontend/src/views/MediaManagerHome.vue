<template>
  <!-- A root of its own: the page does not slide away when its version changes. -->
  <div class="mm-home">
    <component :is="isNew ? FileManagerView : MediaManagerView" />
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted } from 'vue'
import { useFileManagerVersion } from '@/composables/file-manager/useFileManagerVersion'
import { FILE_MANAGER_VERSION } from '@/constants/fileManager'

const MediaManagerView = defineAsyncComponent(() => import('./MediaManagerView.vue'))
const FileManagerView = defineAsyncComponent(() => import('./FileManagerView.vue'))

const { version, loadVersion } = useFileManagerVersion()
const isNew = computed(() => version.value === FILE_MANAGER_VERSION.NEW)

onMounted(loadVersion)
</script>

<style scoped>
.mm-home {
  height: 100%;
  min-height: 0;
}
</style>
