<template>
  <router-link :to="{ name: PORTAL_TAB.WRAPPED }" class="yl">
    <span class="yl-light" aria-hidden="true" />
    <span v-for="n in 6" :key="n" class="yl-spark" aria-hidden="true" />
    <span class="yl-fan" aria-hidden="true">
      <span class="yl-tile" />
      <span class="yl-tile" />
      <span class="yl-tile"><Sparkles :size="20" /></span>
    </span>
    <span class="yl-text">
      <span class="yl-title" :data-text="$t('portal.wrapped.title')">
        {{ $t('portal.wrapped.title') }}
      </span>
      <span class="yl-hint">{{ $t('portal.wrapped.fromProfile') }}</span>
    </span>
    <span class="yl-go" aria-hidden="true"><ChevronRight :size="20" /></span>
  </router-link>
</template>

<script setup>
// A taste of the scenes it opens: their card, their light, a fan of posters as for the months.
import { ChevronRight, Sparkles } from 'lucide-vue-next'
import { PORTAL_TAB } from '@/constants/portal'
</script>

<style scoped>
.yl {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--portal-space-5);
  margin-bottom: var(--portal-space-5);
  padding: var(--portal-space-4) var(--portal-space-5);
  overflow: hidden;
  color: var(--portal-year-ink);
  text-decoration: none;
  background: var(--portal-year-card);
  border: var(--portal-border-width) solid var(--portal-year-glass-edge);
  border-radius: var(--portal-radius-lg);
  transition:
    transform var(--portal-dur-med) ease-out,
    box-shadow var(--portal-dur-med) ease-out;
}
/* The foil of the card that closes the year, wide enough to slide by one of its bands. */
.yl::before {
  position: absolute;
  inset: 0 -30%;
  content: '';
  background: var(--portal-year-card-foil);
  opacity: 0.45;
  animation: yl-foil 18s linear infinite alternate;
}
.yl > * {
  position: relative;
}
/* Crosses the card, then lets it rest. */
.yl > .yl-light {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    105deg,
    transparent 38%,
    var(--portal-year-glass-strong) 50%,
    transparent 62%
  );
  transform: translateX(-100%);
  animation: yl-light 6s ease-in-out infinite;
}

.yl-fan {
  flex: none;
  width: 84px;
  height: 62px;
}
.yl-tile {
  position: absolute;
  bottom: 0;
  left: 21px;
  display: grid;
  place-items: center;
  width: 42px;
  height: 60px;
  background: var(--portal-year-tile-4);
  border: var(--portal-border-width) solid var(--portal-year-glass-edge);
  border-radius: var(--portal-radius-sm);
  box-shadow: var(--portal-shadow-deep);
  transform: rotate(var(--turn, 0deg));
  transform-origin: 50% 130%;
  animation: yl-sway 3.6s ease-in-out infinite alternate;
}
.yl-tile:nth-child(1) {
  --turn: -20deg;

  background: var(--portal-year-tile-5);
}
.yl-tile:nth-child(2) {
  --turn: 20deg;

  background: var(--portal-year-tile-2);
}
.yl-tile:nth-child(3) {
  color: var(--portal-year-hour);
}

.yl-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--portal-space-1);
  min-width: 0;
}
.yl-title {
  position: relative;
  width: max-content;
  max-width: 100%;
  /* The gradient stops at the box, and the tight letters end it before the last one does. */
  padding-inline: 0.04em 0.14em;
  margin-left: -0.04em;
  font-family: var(--portal-font-display);
  font-size: clamp(22px, 2.2vw, 34px);
  font-weight: var(--portal-font-black);
  line-height: var(--portal-lh-tight);
  color: transparent;
  background: var(--portal-year-ink-shine);
  background-clip: text;
}
/* The same word under another light, that comes and goes, as the year does on the first scene. */
.yl-title::after {
  position: absolute;
  inset: 0;
  padding: inherit;
  content: attr(data-text);
  background: var(--portal-year-ink-shine-2);
  background-clip: text;
  animation: yl-shine 2.5s ease-in-out infinite alternate;
}
.yl-hint {
  font-size: var(--portal-text-sm);
  color: var(--portal-year-ink-soft);
}

.yl-go {
  display: grid;
  flex: none;
  place-items: center;
  width: 40px;
  height: 40px;
  background: var(--portal-year-glass-strong);
  border-radius: var(--portal-radius-pill);
  animation: yl-nudge 1.8s ease-in-out infinite alternate;
}

.yl > .yl-spark {
  position: absolute;
  top: var(--y);
  left: var(--x);
  width: 5px;
  height: 5px;
  background: var(--portal-year-hour);
  border-radius: var(--portal-radius-pill);
  opacity: 0;
  animation: yl-spark 3.2s ease-in-out var(--late) infinite;
}
.yl-spark:nth-of-type(2) {
  --x: 14%;
  --y: 18%;
  --late: 0s;
}
.yl-spark:nth-of-type(3) {
  --x: 38%;
  --y: 76%;
  --late: 0.9s;
}
.yl-spark:nth-of-type(4) {
  --x: 55%;
  --y: 22%;
  --late: 1.6s;
}
.yl-spark:nth-of-type(5) {
  --x: 68%;
  --y: 66%;
  --late: 0.4s;
}
.yl-spark:nth-of-type(6) {
  --x: 80%;
  --y: 30%;
  --late: 2.1s;
}
.yl-spark:nth-of-type(7) {
  --x: 90%;
  --y: 78%;
  --late: 1.2s;
}

.yl:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
@media (hover: hover) {
  .yl:hover {
    box-shadow: var(--portal-shadow-accent-strong);
    transform: translateY(-2px);
  }
}

@keyframes yl-foil {
  to {
    transform: translateX(12%);
  }
}
@keyframes yl-light {
  45%,
  100% {
    transform: translateX(100%);
  }
}
@keyframes yl-sway {
  to {
    transform: translateY(-3px) rotate(calc(var(--turn, 0deg) * 1.35));
  }
}
@keyframes yl-shine {
  from {
    opacity: 0;
  }
}
@keyframes yl-nudge {
  to {
    transform: translateX(5px);
  }
}
@keyframes yl-spark {
  40% {
    opacity: 1;
    transform: scale(1.3);
  }
  80% {
    opacity: 0;
    transform: translateY(-10px) scale(0.6);
  }
}

@media (max-width: 480px) {
  .yl {
    gap: var(--portal-space-3);
    padding: var(--portal-space-4);
  }
  /* The whole card opens the page: its room goes to the title. */
  .yl-go {
    display: none;
  }
  .yl-fan {
    width: 72px;
  }
  .yl-tile {
    left: 17px;
    width: 38px;
    height: 56px;
  }
  .yl-title {
    font-size: clamp(16px, 5.5vw, 24px);
  }
  /* Only those that are not behind the words. */
  .yl > .yl-spark:nth-of-type(n + 3):nth-of-type(-n + 6) {
    display: none;
  }
}
@media (prefers-reduced-motion: reduce) {
  .yl,
  .yl::before,
  .yl > .yl-light,
  .yl-tile,
  .yl-title::after,
  .yl-go,
  .yl > .yl-spark {
    transition: none;
    animation: none;
  }
  /* Still, but there. */
  .yl > .yl-spark {
    opacity: 0.8;
  }
}
</style>
