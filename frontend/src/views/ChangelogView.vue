<template>
  <ChangelogPage :versions="versions" :sides="SIDES" :loading="loading" :failed="failed" />
</template>

<script setup>
import { onMounted } from 'vue'
import ChangelogPage from '@/components/changelog/ChangelogPage.vue'
import { useChangelogVersions } from '@/composables/useChangelogVersions'
import { CHANGELOG_SIDE } from '@/constants/changelog'

const SIDES = Object.values(CHANGELOG_SIDE)

const { versions, loading, failed, load } = useChangelogVersions({
  path: '/api/changelog/combined',
  seenPath: '/api/changelog/combined/seen',
})
onMounted(load)
</script>
