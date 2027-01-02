<template>
  <section :aria-labelledby="titleId">
    <h2 :id="titleId" class="pt-news-heading">{{ title }}</h2>
    <p v-if="list.failed" class="pt-news-none" role="alert">
      {{ $t('common.apiError.loadFailed') }}
      <MkButton
        variant="ghost"
        size="sm"
        icon="refresh-cw"
        class="mk-touch-mobile"
        @click="read(true)"
      >
        {{ $t('common.retry') }}
      </MkButton>
    </p>
    <p v-else-if="!list.news.length" class="pt-news-none">
      {{ list.loading ? $t('common.loading') : empty }}
    </p>
    <NewsRow
      v-for="item in list.news"
      :key="item.id"
      :item="item"
      @edit="$emit('edit', item)"
      @remove="$emit('remove', item)"
      @counted="item.stats = $event"
    />
    <PortalLoadMore :show="list.hasMore" :loading="list.loading" @load="read(false)" />
  </section>
</template>

<script setup>
import { useId } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import PortalLoadMore from '@/components/portal/PortalLoadMore.vue'
import NewsRow from '@/components/portal/admin/NewsRow.vue'

const props = defineProps({
  title: { type: String, required: true },
  empty: { type: String, default: '' },
  /** One of the lists of `usePortalNews`. */
  list: { type: Object, required: true },
})
defineEmits(['edit', 'remove'])

const titleId = useId()
const read = reset => props.list.fetchNews(reset, { admin: true })
</script>

<style scoped>
.pt-news-heading {
  margin: var(--space-6) 0 var(--space-2);
  color: var(--text-primary);
  font-size: var(--text-md);
  font-weight: var(--font-bold);
}
.pt-news-none {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding-block: var(--space-3);
  color: var(--text-muted);
  font-size: var(--text-sm);
}
</style>
