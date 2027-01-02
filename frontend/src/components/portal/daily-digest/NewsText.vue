<template>
  <!-- Filtered by the server on write and on read, then again here as defence in depth. -->
  <!-- eslint-disable-next-line vue/no-v-html -->
  <div class="news-text" v-html="sanitizeHtml(html, IN_A_NEW_TAB)" />
</template>

<script setup>
import { sanitizeHtml } from '@/utils/sanitizeHtml'
import '@/assets/styles/portal/news-text.css'

// A link leaves the portal open behind it. The server adds the `rel` that goes with it.
const IN_A_NEW_TAB = { ADD_ATTR: ['target'] }

defineProps({
  html: { type: String, required: true },
})
</script>
