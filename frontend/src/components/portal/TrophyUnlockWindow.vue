<template>
  <!-- The region is always there: a screen reader reads what comes into one it knows. -->
  <div class="tw" role="status" :style="{ '--tw-top': `${top}px` }">
    <Transition name="tw-card">
      <div
        v-if="card"
        class="tw-card"
        @pointerenter="held = true"
        @pointerleave="held = false"
        @focusin="held = true"
        @focusout="held = false"
      >
        <span class="tw-confetti" aria-hidden="true">
          <span v-for="(bit, i) in CONFETTI" :key="i" class="tw-bit" :style="bit" />
        </span>
        <button type="button" class="tw-open" @click="leave(open)">
          <component :is="icon" :size="28" class="tw-icon" aria-hidden="true" />
          <span class="tw-text">
            <span class="tw-title">{{ $t('portal.trophyWindow.title') }}</span>
            <span class="tw-name">
              {{
                card.trophy
                  ? $t(card.trophy.name_key)
                  : $t('portal.trophyWindow.others', { n: card.others }, card.others)
              }}
            </span>
            <span v-if="!card.trophy" class="tw-more">{{ $t('portal.trophyWindow.seeAll') }}</span>
            <span v-else-if="card.trophy.xp" class="tw-more">+{{ card.trophy.xp }} XP</span>
          </span>
        </button>
        <button
          type="button"
          class="tw-close"
          :aria-label="$t('common.close')"
          @click="leave(close)"
        >
          <X :size="18" aria-hidden="true" />
        </button>
      </div>
    </Transition>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, toRef, watch } from 'vue'
import { X } from 'lucide-vue-next'
import { useTrophyWindow } from '@/composables/portal/useTrophyWindow'
import { ICON_MAP, Trophy } from '@/utils/portal/iconMap'

const props = defineProps({
  // The windows that open by themselves on arrival have had their turn.
  ready: { type: Boolean, default: false },
})

// Spread over the card, and never two neighbours at once.
const CONFETTI = Array.from({ length: 20 }, (_, i) => ({
  left: `${(i * 37) % 100}%`,
  animationDelay: `${(i % 6) * 50}ms`,
}))

const { card, held, open, close } = useTrophyWindow(toRef(props, 'ready'))
const icon = computed(() => ICON_MAP[card.value?.trophy?.icon] || Trophy)

// The button goes with the card: the keyboard goes on from the page, and comes back there once
// the wall closes, instead of starting over from the top bar. Only if the button holds it: in
// Safari a tap gives it no focus, and there is nothing to hand over.
function leave(action) {
  if (document.activeElement?.closest('.tw-card')) {
    document.getElementById('main-content')?.focus({ preventScroll: true })
  }
  action()
}

// Right under the top bar and the strips below it, whose heights change with the page.
const top = ref(0)
function place() {
  const strips = [...document.querySelectorAll('.pt-nav, .pt-dpb, .pt-evb')]
  top.value = Math.max(0, ...strips.map(strip => Math.round(strip.getBoundingClientRect().bottom)))
}
watch(card, shown => {
  if (shown) place()
})
onMounted(() => window.addEventListener('resize', place))
onBeforeUnmount(() => window.removeEventListener('resize', place))
</script>

<style scoped>
.tw {
  position: fixed;
  top: calc(var(--tw-top) + var(--portal-space-2));
  left: 0;
  right: 0;
  /* Over the page; under the top bar, whose menus open over it, and under every window. */
  z-index: 90;
  display: flex;
  justify-content: center;
  padding-left: max(var(--portal-space-3), env(safe-area-inset-left, 0px));
  padding-right: max(var(--portal-space-3), env(safe-area-inset-right, 0px));
  pointer-events: none;
}
.tw-card {
  position: relative;
  display: flex;
  align-items: stretch;
  width: 100%;
  max-width: 420px;
  overflow: hidden;
  border: var(--portal-border-width) solid rgb(var(--portal-color-warning-rgb), 0.4);
  border-radius: var(--portal-radius-lg);
  background:
    linear-gradient(
      135deg,
      rgb(var(--portal-color-warning-rgb), 0.2),
      rgb(var(--portal-color-premium-rgb), 0.15)
    ),
    var(--portal-panel-bg-dark);
  box-shadow: var(--portal-shadow-popup);
  color: var(--portal-text-primary);
  pointer-events: auto;
}
.tw-open {
  display: flex;
  flex: 1;
  align-items: center;
  gap: var(--portal-space-4);
  min-width: 0;
  padding: var(--portal-space-3) 0 var(--portal-space-3) var(--portal-space-4);
  border: none;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.tw-icon {
  flex-shrink: 0;
  color: var(--portal-color-warning);
}
.tw-text {
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-0-5);
  min-width: 0;
}
.tw-title {
  font-size: var(--portal-text-2xs);
  font-weight: var(--portal-font-extrabold);
  letter-spacing: var(--portal-tracking-eyebrow);
  text-transform: uppercase;
  color: var(--portal-color-warning);
}
.tw-name {
  font-family: var(--portal-font-display);
  font-size: var(--portal-text-md);
  font-weight: var(--portal-font-black);
  overflow-wrap: anywhere;
}
.tw-more {
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-bold);
  color: var(--portal-color-warning);
}
.tw-close {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: var(--portal-touch-target);
  min-height: var(--portal-touch-target);
  border: none;
  background: transparent;
  color: var(--portal-text-body-muted);
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
@media (hover: hover) {
  .tw-open:hover {
    background: var(--portal-surface-2);
  }
  .tw-close:hover {
    color: var(--portal-text-primary);
  }
}
/* Drawn inside: the card clips what goes past its edge. */
.tw-open:focus-visible,
.tw-close:focus-visible {
  border-radius: var(--portal-radius-lg);
  outline: var(--portal-focus-ring);
  outline-offset: calc(-1 * var(--portal-focus-ring-offset));
}

.tw-confetti {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.tw-bit {
  position: absolute;
  top: -10%;
  width: 6px;
  height: 6px;
  background: var(--portal-color-warning);
  animation: tw-fall 2s ease-out both;
}
.tw-bit:nth-child(5n + 1) {
  background: var(--portal-color-error);
}
.tw-bit:nth-child(5n + 2) {
  background: var(--portal-color-success);
}
.tw-bit:nth-child(5n + 3) {
  background: var(--portal-color-info);
}
.tw-bit:nth-child(5n + 4) {
  background: var(--portal-color-premium);
}
@keyframes tw-fall {
  to {
    transform: translateY(120px) rotate(720deg) scale(0.5);
    opacity: 0;
  }
}

.tw-card-enter-active {
  transition:
    transform var(--portal-dur-slower) var(--portal-ease-emphasis),
    opacity var(--portal-dur-slower) ease;
}
.tw-card-leave-active {
  transition:
    transform var(--portal-dur-slow) ease,
    opacity var(--portal-dur-slow) ease;
}
.tw-card-enter-from,
.tw-card-leave-to {
  transform: translateY(-20px);
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .tw-confetti {
    display: none;
  }
  .tw-card-enter-active,
  .tw-card-leave-active {
    transition: none;
  }
}
</style>
