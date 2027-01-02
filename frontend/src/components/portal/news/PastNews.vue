<template>
  <article class="dd-more-item" :class="{ 'dd-more-item--open': isOpen }">
    <h2 class="pni-head">
      <button
        type="button"
        class="dd-more-row"
        :aria-expanded="isOpen ? 'true' : 'false'"
        @click="toggle"
      >
        <span class="dd-badge" :class="view.badgeClass">{{ $t(view.typeKey) }}</span>
        <span class="dd-more-title">{{ view.title }}</span>
        <span class="dd-more-date">{{ date }}</span>
        <span class="dd-chev" :class="{ 'dd-chev--up': isOpen }">
          <ChevronDown :size="16" aria-hidden="true" />
        </span>
      </button>
    </h2>
    <div v-if="isOpen" class="dd-more-body">
      <img
        v-if="view.imageUrl && !imageFailed"
        class="pni-image"
        :src="view.imageUrl"
        alt=""
        @error="imageFailed = true"
      />
      <NewsText :html="view.html" />
      <p v-if="view.over" class="pni-over">{{ $t('portal.newsHistory.news.over') }}</p>
      <NewsReactions
        v-if="view.reactions"
        :reactions="view.reactions"
        :over="view.over"
        @react="react(item.member, item, $event)"
      />
    </div>
  </article>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ChevronDown } from 'lucide-vue-next'
import NewsReactions from '@/components/portal/daily-digest/NewsReactions.vue'
import NewsText from '@/components/portal/daily-digest/NewsText.vue'
import { useNewsActivity } from '@/composables/portal/useNewsActivity'
import { localizedDate } from '@/utils/datetime'
import { newsView } from '@/utils/portal/dailyDigest'

const props = defineProps({
  item: { type: Object, required: true },
})

const { noteOpened, react } = useNewsActivity()
const isOpen = ref(false)
const imageFailed = ref(false)
const view = computed(() => newsView(props.item))
// With its year: some are from long ago.
const date = computed(() => localizedDate(props.item.created_at, { dateStyle: 'medium' }))

function toggle() {
  isOpen.value = !isOpen.value
  if (isOpen.value) noteOpened(props.item.member, props.item.id)
}
</script>

<style scoped>
.pni-head {
  margin: 0;
  font-size: inherit;
  font-weight: inherit;
}
.pni-image {
  display: block;
  max-width: 100%;
  max-height: 260px;
  margin-bottom: var(--portal-space-3);
  border-radius: var(--portal-radius-md);
}
/* The bar at the bottom of a phone covers the page: the smileys open above it. */
.dd-more-body :deep(.nre-more) {
  scroll-margin-bottom: var(--portal-bottom-nav-space);
}
.pni-over {
  margin: 0 0 var(--portal-space-1-5);
  color: var(--portal-text-muted-solid);
  font-size: var(--portal-text-xs);
}
</style>
