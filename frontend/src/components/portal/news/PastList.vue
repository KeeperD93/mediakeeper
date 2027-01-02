<template>
  <div>
    <p v-if="!items && !failed" class="pnl-note">{{ $t('common.loading') }}</p>
    <p v-else-if="items && !items.length" class="pnl-note">{{ empty }}</p>
    <ul v-else-if="items" class="pnl">
      <li v-for="item in items" :key="item.id">
        <component :is="itemView" :item="item" />
      </li>
    </ul>
    <p v-if="failed" class="pnl-note" role="alert">
      {{ $t('common.apiError.loadFailed') }}
      <button type="button" class="dd-link-button" @click="loadMore">
        {{ $t('common.retry') }}
      </button>
    </p>
    <PortalLoadMore v-else :show="Boolean(nextCursor)" :loading="loading" @load="loadMore" />
  </div>
</template>

<script setup>
import { onMounted, watch } from 'vue'
import PortalLoadMore from '@/components/portal/PortalLoadMore.vue'
import { usePastItems } from '@/composables/portal/usePastItems'
import '@/assets/styles/portal/daily-digest-common.css'
import '@/assets/styles/portal/daily-digest-news.css'

const props = defineProps({
  path: { type: String, required: true },
  /** The component that draws one of them, given as `item`. */
  itemView: { type: Object, required: true },
  empty: { type: String, required: true },
  /** Called with all those on screen, each time more of them come, and whom these were read for. */
  noteShown: { type: Function, default: null },
})

const { items, loading, failed, nextCursor, loadMore } = usePastItems(props.path)
watch(items, list =>
  props.noteShown?.(
    list.at(-1)?.member,
    list.map(item => item.id),
  ),
)
onMounted(loadMore)
</script>

<style scoped>
.pnl {
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
/* Cut beside its date, a title reads whole once unfolded. */
.pnl :deep(.dd-more-item--open .dd-more-title) {
  white-space: normal;
  overflow-wrap: anywhere;
}
.pnl-note {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--portal-space-3);
  margin: 0;
  padding-block: var(--portal-space-3);
  color: var(--portal-text-muted-solid);
  font-size: var(--portal-text-sm);
}
</style>
