<template>
  <div class="pnh mk-page-root">
    <header>
      <h1 class="pnh-title">{{ $t('portal.newsHistory.title') }}</h1>
      <p class="pnh-sub">{{ $t('portal.newsHistory.subtitle') }}</p>
    </header>
    <div class="arr-pills pnh-kinds" role="group" :aria-label="$t('portal.newsHistory.title')">
      <button
        v-for="kind in Object.keys(KINDS)"
        :key="kind"
        type="button"
        class="arr-pill"
        :class="{ 'arr-pill--active': shown === kind }"
        :aria-pressed="shown === kind ? 'true' : 'false'"
        @click="shown = kind"
      >
        {{ $t(`portal.newsHistory.${kind}.title`) }}
      </button>
    </div>
    <!-- Each keeps what it read: going from one to the other and back loses nothing. -->
    <KeepAlive>
      <PastList
        :key="shown"
        :path="KINDS[shown].path"
        :item-view="KINDS[shown].view"
        :empty="$t(`portal.newsHistory.${shown}.empty`)"
        :note-shown="KINDS[shown].noteShown"
      />
    </KeepAlive>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import PastList from '@/components/portal/news/PastList.vue'
import PastNews from '@/components/portal/news/PastNews.vue'
import PastPoll from '@/components/portal/news/PastPoll.vue'
import { useNewsActivity } from '@/composables/portal/useNewsActivity'
import '@/assets/styles/portal/admin-rich-row-header.css'

const { noteShown } = useNewsActivity()
const KINDS = {
  news: { path: '/api/portal/news/history', view: PastNews, noteShown },
  polls: { path: '/api/portal/polls/history', view: PastPoll },
}
const shown = ref('news')
</script>

<style scoped>
.pnh {
  box-sizing: border-box;
  /* One width, whatever it holds. The layout keeps it clear of the bars, above and below. */
  width: min(100%, 880px);
  /* Scrolled to the end, the last smileys stand above the owl. */
  margin: 0 auto var(--portal-fab-space);
  padding-inline: var(--portal-space-3-5);
}
.pnh-title {
  margin: 0;
  color: var(--portal-text-primary-solid);
  font-size: var(--portal-text-xl);
  font-weight: var(--portal-font-extrabold);
  line-height: var(--portal-lh-compact);
}
.pnh-sub {
  margin: var(--portal-space-1) 0 0;
  color: var(--portal-text-muted-solid);
  font-size: var(--portal-text-sm);
}
.pnh-kinds {
  margin-block: var(--portal-space-4);
}
</style>
