<template>
  <span class="yp" :class="`yp--${(index % TILES) + 1}`">
    <img
      v-if="line?.poster_url && !broken"
      :src="large ? largePicture(line.poster_url) : line.poster_url"
      alt=""
      draggable="false"
      @error="broken = true"
    />
    <span v-else-if="line" class="yp-made">
      <component :is="isTv(line) ? Tv : Film" :size="28" aria-hidden="true" />
      <span v-if="named">{{ line.title }}</span>
    </span>
    <span v-if="caption" class="yp-caption">
      <span>{{ caption }}</span>
    </span>
  </span>
</template>

<script setup>
import { ref, watch } from 'vue'
import { Film, Tv } from 'lucide-vue-next'
import { isTv } from '@/constants/media'
import { largePicture } from '@/utils/portal/largePicture'

const TILES = 6

const props = defineProps({
  // A title as the server tells it, `null` for an empty place.
  line: { type: Object, default: null },
  caption: { type: String, default: '' },
  // Which of the made-up posters stands in.
  index: { type: Number, default: 0 },
  // Whether a made-up one says its title.
  named: { type: Boolean, default: true },
  // Drawn taller than a card.
  large: { type: Boolean, default: false },
})

// The media server has it no more.
const broken = ref(false)
watch(
  () => props.line?.poster_url,
  () => (broken.value = false),
)
</script>

<style scoped>
.yp {
  position: relative;
  display: block;
  width: 100%;
  aspect-ratio: var(--portal-aspect-poster);
  overflow: hidden;
  color: var(--portal-year-ink);
  text-align: left;
  border-radius: var(--portal-radius-lg);
}
.yp--1 {
  background: var(--portal-year-tile-1);
}
.yp--2 {
  background: var(--portal-year-tile-2);
}
.yp--3 {
  background: var(--portal-year-tile-3);
}
.yp--4 {
  background: var(--portal-year-tile-4);
}
.yp--5 {
  background: var(--portal-year-tile-5);
}
.yp--6 {
  background: var(--portal-year-tile-6);
}
.yp img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  pointer-events: none;
}
.yp-made {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-2);
  padding: var(--portal-space-3);
  overflow: hidden;
  font-weight: var(--portal-font-extrabold);
  line-height: var(--portal-lh-display);
  overflow-wrap: anywhere;
}
.yp-made svg {
  flex-shrink: 0;
}
.yp-caption {
  position: absolute;
  inset: auto 0 0;
  padding: var(--portal-space-8) var(--portal-space-3) var(--portal-space-2-5);
  font-weight: var(--portal-font-extrabold);
  line-height: var(--portal-lh-display);
  background: linear-gradient(transparent, var(--portal-poster-shade) 70%);
}
.yp-caption span {
  display: -webkit-box;
  overflow: hidden;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}
</style>
