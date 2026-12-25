<template>
  <PortalDiscoverPage :key="$route.params.slug" :title="platform.label" :endpoint="endpoint" />
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { PLATFORMS } from '@/constants/portal-home'
import PortalDiscoverPage from './PortalDiscoverPage.vue'

const route = useRoute()

const platform = computed(
  () => PLATFORMS.find(({ key }) => key === route.params.slug) ?? PLATFORMS[0],
)
const endpoint = computed(() => `/api/portal/catalog/browse-platform/${platform.value.key}`)
</script>
