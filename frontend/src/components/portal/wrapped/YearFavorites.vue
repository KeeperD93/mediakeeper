<template>
  <YearSection :heading="heading">
    <ol class="yv-list">
      <li v-for="title in titles" :key="title.title + title.tmdb_id">
        <component
          :is="title.tmdb_id ? 'router-link' : 'div'"
          :to="title.tmdb_id ? pageOf(title) : undefined"
          class="yv-title"
          :class="{ 'yv-title--link': title.tmdb_id }"
        >
          <span class="yv-poster">
            <img
              v-if="title.poster_url && !broken.has(title.poster_url)"
              :src="title.poster_url"
              alt=""
              loading="lazy"
              @error="broken.add(title.poster_url)"
            />
            <component :is="isTv(title) ? Tv : Film" v-else :size="18" aria-hidden="true" />
          </span>
          <span class="yv-text">
            <span class="yv-name">{{ title.title }}</span>
            <span class="yv-time">{{ formatTime(title.minutes, t) }}</span>
          </span>
        </component>
      </li>
    </ol>
  </YearSection>
</template>

<script setup>
import { reactive } from 'vue'
import { useI18n } from 'vue-i18n'
import { Film, Tv } from 'lucide-vue-next'
import YearSection from '@/components/portal/wrapped/YearSection.vue'
import { formatTime } from '@/composables/portal/useProfileXp'
import { isTv } from '@/constants/media'
import { PORTAL_TAB } from '@/constants/portal'

defineProps({
  heading: { type: String, required: true },
  // Films or series, the one most time went to first.
  titles: { type: Array, required: true },
})

const { t } = useI18n()
// Posters the media server no longer has.
const broken = reactive(new Set())

const pageOf = title => ({
  name: PORTAL_TAB.MEDIA_DETAIL,
  params: { type: title.media_type, id: title.tmdb_id },
})
</script>

<style scoped>
.yv-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--portal-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
.yv-title {
  display: flex;
  align-items: center;
  gap: var(--portal-space-3);
  min-width: 0;
  padding: var(--portal-space-2);
  color: inherit;
  text-decoration: none;
  background: var(--portal-surface-2);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-md);
}
.yv-poster {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: var(--portal-wizard-icon-tile);
  aspect-ratio: 2 / 3;
  overflow: hidden;
  color: var(--portal-text-muted-solid);
  background: var(--portal-poster-bg);
  border-radius: var(--portal-radius-xs);
}
.yv-poster img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.yv-text {
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-0-5);
  min-width: 0;
}
.yv-name {
  overflow: hidden;
  font-size: var(--portal-text-base);
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.yv-time {
  font-size: var(--portal-text-sm);
  color: var(--portal-text-body-muted);
}
.yv-title--link:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
@media (hover: hover) {
  .yv-title--link:hover {
    background: var(--portal-surface-4);
  }
}
</style>
