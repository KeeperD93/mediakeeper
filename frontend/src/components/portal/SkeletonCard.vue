<template>
  <div class="pt-skeleton" :style="{ '--pt-skeleton-base-w': width }">
    <div class="pt-skeleton-poster">
      <div class="pt-shimmer" />
    </div>
    <div v-if="showInfo" class="pt-skeleton-info">
      <div class="pt-skeleton-line pt-shimmer pt-skeleton-line--title" />
      <div class="pt-skeleton-line pt-shimmer pt-skeleton-line--sub" />
    </div>
  </div>
</template>

<script setup>
defineProps({
  width: { type: String, default: '160px' },
  showInfo: { type: Boolean, default: true },
})
</script>

<style scoped>
/* Width, and the phone clamp below, follow MediaCard's own rules: a row of
   placeholders must be exactly as tall as the row of posters that replaces
   it. The e2e home-loading spec measures both and fails if they drift. */
.pt-skeleton {
  flex-shrink: 0;
  width: var(--pt-skeleton-base-w, 160px);
}
@media (max-width: 767px) {
  .pt-skeleton {
    width: clamp(108px, 30vw, calc(var(--pt-skeleton-base-w, 160px) * 0.65));
  }
}
.pt-skeleton-poster {
  width: 100%;
  /* The same box a real poster draws (.mk-poster__art): its 1.503 ratio, not
     a flat 2/3, and the portal's own radius and backdrop. A row of these is
     then exactly as tall as the row of posters that replaces it. */
  aspect-ratio: 1 / 1.503;
  border-radius: var(--portal-radius-lg);
  background: var(--portal-poster-bg);
  overflow: hidden;
  position: relative;
}
.pt-skeleton-info {
  /* Same box as .mk-poster__info, which a real poster shows on a phone. */
  margin-top: 8px;
  padding: 0 2px;
}
.pt-skeleton-line {
  border-radius: var(--portal-radius-xs);
  background: var(--portal-surface-5);
  position: relative;
  overflow: hidden;
}
.pt-skeleton-line--title {
  width: 80%;
  /* Two reserved lines, like .mk-poster__info-title. */
  font-size: var(--portal-text-2xs);
  line-height: var(--portal-lh-compact);
  min-height: 2.6em;
}
.pt-skeleton-line--sub {
  width: 40%;
  /* The year + rating line of .mk-poster__info-meta. */
  font-size: var(--portal-text-3xs);
  min-height: 1.3em;
  margin-top: 2px;
}

.pt-shimmer {
  position: relative;
  overflow: hidden;
}
.pt-shimmer::after {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(90deg, transparent 0%, var(--portal-surface-2) 50%, transparent 100%);
  animation: pt-shimmer-wave 1.5s infinite;
}

@keyframes pt-shimmer-wave {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(100%);
  }
}

@media (prefers-reduced-motion: reduce) {
  .pt-shimmer::after {
    animation: none;
  }
}

/* A real poster hides its title + year wherever there is a pointer, the
   overlay panel taking over (.mk-poster__info). Follow it, or the skeleton
   would stand taller than the row it is holding the place for. */
@media (hover: hover) {
  .pt-skeleton-info {
    display: none;
  }
}
</style>
