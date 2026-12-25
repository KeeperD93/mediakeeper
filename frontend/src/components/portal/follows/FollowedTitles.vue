<template>
  <div class="flw">
    <div v-if="loading" class="flw-note"><MkSpinner size="sm" /></div>

    <div v-else-if="failed" class="flw-note" role="alert">
      <p>{{ $t('portal.follows.loadFailed') }}</p>
      <button type="button" class="flw-retry" @click="load">{{ $t('common.retry') }}</button>
    </div>

    <p v-else-if="!items.length && !nextCursor" class="flw-note">{{ $t(`${scope}.empty`) }}</p>

    <ul v-else class="flw-list">
      <li v-for="item in items" :key="item.tmdb_id" class="flw-item">
        <router-link :to="pageOf(item)" class="flw-link" @click="$emit('open')">
          <span class="flw-poster">
            <img v-if="item.poster_url" :src="item.poster_url" alt="" loading="lazy" />
            <component :is="isTv(item) ? Tv : Film" v-else :size="18" aria-hidden="true" />
          </span>
          <span class="flw-text">
            <span class="flw-title">{{ item.title }}</span>
            <span v-if="!isTv(item)" class="flw-date">{{ releaseOf(item) }}</span>
          </span>
        </router-link>
        <button
          type="button"
          class="flw-remove"
          :title="$t(`${scope}.stop`)"
          :aria-label="$t(`${scope}.stopNamed`, { title: item.title })"
          @click="remove(item)"
        >
          <X :size="16" aria-hidden="true" />
        </button>
      </li>
    </ul>

    <PortalLoadMore :show="!!nextCursor" :loading="loadingMore" @load="loadMore" />
  </div>
</template>

<script setup>
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { Film, Tv, X } from 'lucide-vue-next'
import MkSpinner from '@/components/common/MkSpinner.vue'
import PortalLoadMore from '@/components/portal/PortalLoadMore.vue'
import { useFollowedTitles } from '@/composables/portal/useFollows'
import { isTv } from '@/constants/media'
import { PORTAL_TAB } from '@/constants/portal'
import { localizedDay } from '@/utils/datetime'

const props = defineProps({
  // One of MEDIA_TYPE: the series followed, or the films waited for.
  mediaType: { type: String, required: true },
})
// The page of a title was asked for: whatever this list opened in can close.
defineEmits(['open'])

const { t } = useI18n()
const { items, loading, failed, nextCursor, loadingMore, load, loadMore, remove } =
  useFollowedTitles(props.mediaType)
const scope = `portal.follows.${props.mediaType}`

const pageOf = item => ({
  name: PORTAL_TAB.MEDIA_DETAIL,
  params: { type: item.media_type, id: item.tmdb_id },
})

function releaseOf({ release_date: date, is_out: isOut }) {
  if (!date) return t(`${scope}.noDate`)
  return t(isOut ? `${scope}.cameOut` : `${scope}.comesOut`, { date: localizedDay(date) })
}

onMounted(load)
</script>

<style scoped>
.flw-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr));
  gap: var(--portal-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
.flw-item {
  display: flex;
  align-items: center;
  min-width: 0;
  background: var(--portal-surface-2);
  border: 1px solid var(--portal-border-default);
  border-radius: var(--portal-radius-md);
}
.flw-link {
  display: flex;
  flex: 1;
  align-items: center;
  gap: var(--portal-space-3);
  min-width: 0;
  padding: var(--portal-space-2);
  color: inherit;
  text-decoration: none;
  border-radius: var(--portal-radius-md);
}
.flw-poster {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 40px;
  aspect-ratio: 2 / 3;
  overflow: hidden;
  color: var(--portal-text-muted);
  background: var(--portal-surface-3);
  border-radius: var(--portal-radius-xs);
}
.flw-poster img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.flw-text {
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-0-5);
  min-width: 0;
}
.flw-title {
  overflow: hidden;
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.flw-date {
  font-size: var(--portal-text-xs);
  color: var(--portal-text-body-muted);
}
.flw-remove {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: var(--portal-touch-target);
  height: var(--portal-touch-target);
  color: var(--portal-text-body-muted);
  cursor: pointer;
  background: none;
  border: none;
  -webkit-tap-highlight-color: transparent;
}
.flw-note {
  margin: 0;
  padding: var(--portal-space-4);
  font-size: var(--portal-text-sm);
  color: var(--portal-text-body-muted);
  text-align: center;
}
.flw-retry {
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-4);
  margin-top: var(--portal-space-2);
  color: var(--portal-text-primary);
  cursor: pointer;
  background: var(--portal-surface-3);
  border: 1px solid var(--portal-border-default);
  border-radius: var(--portal-radius-btn);
}
.flw-link:focus-visible,
.flw-remove:focus-visible,
.flw-retry:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
@media (hover: hover) {
  .flw-link:hover .flw-title {
    text-decoration: underline;
  }
  .flw-remove:hover {
    color: var(--portal-text-primary);
  }
}
</style>
