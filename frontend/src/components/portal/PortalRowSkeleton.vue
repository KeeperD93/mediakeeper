<template>
  <!-- A row holding its own place while its titles are on their way. It wears
       the real carousel's classes — section, header, track — so its height
       comes from the same rhythm and the same poster box, and the row that
       replaces it lands without moving anything. Decorative for a screen
       reader: there is nothing here to read yet. -->
  <section class="pt-carousel pt-rowskel" aria-hidden="true">
    <div class="pt-carousel-header">
      <!-- The zero-width space gives the heading its real line box, so the
           header is exactly as tall as the one it stands in for. -->
      <h3 class="pt-carousel-title">
        &#8203;
        <span class="pt-rowskel-title" />
      </h3>
    </div>
    <div class="pt-carousel-track">
      <SkeletonCard v-for="i in count" :key="i" :width="cardWidth" />
    </div>
  </section>
</template>

<script setup>
import SkeletonCard from '@/components/portal/SkeletonCard.vue'

defineProps({
  // Same default as MediaCarousel's card-width, so a row of placeholders is
  // the size of the row it stands in for.
  cardWidth: { type: String, default: '185px' },
  // Enough to fill the widest screen; the track clips the rest.
  count: { type: Number, default: 10 },
})
</script>

<style scoped>
/* The track never scrolls while it holds a place: there is nothing to reach. */
.pt-rowskel .pt-carousel-track {
  overflow: hidden;
}
/* Sits inside the real h3, so the header keeps its own height. */
.pt-rowskel-title {
  display: inline-block;
  width: 180px;
  height: 0.7em;
  border-radius: var(--portal-radius-xs);
  background: var(--portal-surface-5);
}
</style>
