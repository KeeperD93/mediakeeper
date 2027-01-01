<template>
  <ChangelogPage
    :versions="versions"
    :sides="[CHANGELOG_SIDE.PORTAL]"
    :loading="loading"
    :failed="failed"
    :title="$t('portal.changelog.title')"
  />
</template>

<script setup>
import { onMounted } from 'vue'
import ChangelogPage from '@/components/changelog/ChangelogPage.vue'
import { useChangelogVersions } from '@/composables/useChangelogVersions'
import { CHANGELOG_SIDE } from '@/constants/changelog'

const { versions, loading, failed, load } = useChangelogVersions({
  path: '/api/portal/changelog/',
  seenPath: '/api/portal/changelog/seen',
  shape: ({ version, date, categories }) => ({ version, date, portal: categories }),
  seen: answer => ({ version: answer.current_version }),
})
onMounted(load)
</script>
