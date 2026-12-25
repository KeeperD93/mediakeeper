<template>
  <div>
    <TabStrip v-model="view" :tabs="views" />
    <AdminNews v-if="view === ADMIN_NEWS_VIEW.NEWS" />
    <AdminPolls v-else />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Newspaper, Vote } from 'lucide-vue-next'

import TabStrip from '@/components/common/TabStrip.vue'
import AdminNews from '@/components/portal/admin/AdminNews.vue'
import AdminPolls from '@/components/portal/admin/AdminPolls.vue'
import { ADMIN_NEWS_VIEW } from '@/constants/polls'

const { t } = useI18n()

const view = ref(ADMIN_NEWS_VIEW.NEWS)
const views = computed(() => [
  { id: ADMIN_NEWS_VIEW.NEWS, label: t('portal.admin.tabs.news'), icon: Newspaper },
  { id: ADMIN_NEWS_VIEW.POLLS, label: t('portal.admin.polls.title'), icon: Vote },
])
</script>
