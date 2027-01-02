<template>
  <div class="pt-news-preview">
    <p class="pt-field-label">{{ $t('portal.admin.news.preview.full') }}</p>
    <div class="pt-news-preview-page">
      <DigestNews :news="[shown]" @react="react" />
    </div>
    <p class="pt-field-label">{{ $t('portal.admin.news.preview.compact') }}</p>
    <div class="pt-news-preview-page">
      <DigestCompactNews :news="[shown]" @react="react" />
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
// The very blocks of « What's new today? », in both views, on the background of the portal.
import '@/assets/styles/portal/daily-digest-common.css'
import '@/assets/styles/portal/daily-digest-full.css'
import '@/assets/styles/portal/daily-digest-compact.css'
import DigestCompactNews from '@/components/portal/daily-digest/DigestCompactNews.vue'
import DigestNews from '@/components/portal/daily-digest/DigestNews.vue'

const props = defineProps({
  /** The item as the members would get it. */
  item: { type: Object, required: true },
})

// The smileys answer as they will, and nothing is sent: this item is nobody's yet.
const reactions = ref(props.item.reactions)
const shown = computed(() => ({ ...props.item, reactions: reactions.value }))

function react(_id, reaction) {
  reactions.value = { counts: reaction ? { [reaction]: 1 } : {}, mine: reaction }
}
</script>

<style scoped>
/* The blocks follow the width they are given, as in the window of the portal. */
.pt-news-preview-page {
  container: dd / inline-size;
  padding: var(--portal-space-3);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-lg);
  background: var(--portal-bg-primary);
  color: var(--portal-text-primary-solid);
}
</style>
