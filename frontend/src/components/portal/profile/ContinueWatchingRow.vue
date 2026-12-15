<template>
  <section v-if="items.length" class="dp-section dp-cw-section">
    <h3 class="dp-section-title">{{ $t('portal.sections.continueWatching') }}</h3>
    <div ref="cwTrackRef" class="dp-cw-track" @scroll="cwOnScroll">
      <a
        v-for="item in safeItems"
        :key="item.emby_item_id || item.id"
        :href="item.embyHref"
        target="_blank"
        rel="noopener noreferrer"
        class="dp-cw-card"
      >
        <!-- Decorative: the title right below already names the card. -->
        <img :src="item.image_url" alt="" class="dp-cw-img" loading="lazy" />
        <div class="dp-cw-info">
          <span class="dp-cw-title">{{ item.title }}</span>
          <span v-if="item.episodeLabel" class="dp-cw-ep">{{ item.episodeLabel }}</span>
        </div>
        <div
          v-if="item.progress_percent"
          class="dp-cw-progress"
          role="progressbar"
          :aria-valuenow="item.progress_percent"
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-label="$t('portal.continueWatching.progress', { n: item.progress_percent })"
        >
          <div class="dp-cw-progress-fill" :style="{ width: item.progress_percent + '%' }" />
        </div>
      </a>
    </div>
    <button
      class="pt-carousel-arrow pt-carousel-arrow--left dp-cw-arrow"
      :class="{ 'pt-carousel-arrow--visible': cwCanLeft }"
      :aria-label="$t('common.previous')"
      @click="cwScroll(-1)"
    >
      <ChevronLeft :size="26" :stroke-width="2.8" />
    </button>
    <button
      class="pt-carousel-arrow pt-carousel-arrow--right dp-cw-arrow"
      :class="{ 'pt-carousel-arrow--visible': cwCanRight }"
      :aria-label="$t('common.next')"
      @click="cwScroll(1)"
    >
      <ChevronRight :size="26" :stroke-width="2.8" />
    </button>
  </section>
</template>

<script setup>
import { computed, toRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCarouselArrows } from '@/composables/portal/useCarouselArrows'
import { ChevronLeft, ChevronRight } from 'lucide-vue-next'
import { safeHref } from '@/utils/safeUrl'

const props = defineProps({
  items: { type: Array, default: () => [] },
})

const { t } = useI18n()

// Which episode is being resumed, the short way Emby labels one: "S2:E2".
// Specials and odd numbering can arrive without a season or an episode
// number; the episode title alone still says something useful.
function episodeLabel(item) {
  const { season_number: season, episode_number: episode } = item
  const title = item.episode_title || ''
  if (season == null || episode == null) return title
  const key = title ? 'episodeWithTitle' : 'episode'
  return t(`portal.continueWatching.${key}`, { season, episode, title })
}

// Precompute a scheme-safe Emby deep-link per card (dead '#' if unsafe).
const safeItems = computed(() =>
  props.items.map(item => ({
    ...item,
    embyHref: safeHref(item.emby_url) || '#',
    episodeLabel: episodeLabel(item),
  })),
)

const itemsRef = toRef(props, 'items')
const {
  trackRef: cwTrackRef,
  canScrollLeft: cwCanLeft,
  canScrollRight: cwCanRight,
  onScroll: cwOnScroll,
  scroll: cwScroll,
} = useCarouselArrows(itemsRef)
</script>
