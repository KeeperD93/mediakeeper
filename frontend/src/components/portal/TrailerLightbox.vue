<template>
  <!--
    Fullscreen trailer lightbox.

    - Closes on Escape, on the floating close button (which only appears
      when the user moves their mouse) or on backdrop click.
    - Renders either a real <video> tag (Emby local trailer streamed via
      the backend proxy) or a sandboxed iframe (YouTube/Vimeo).
    - One that YouTube refuses, gone or blocked for the country, gives way to the
      next by itself; "try another" is for one that plays but is not the right one.
  -->
  <Teleport to="body">
    <div
      ref="panelRef"
      class="pt-tlb"
      role="dialog"
      aria-modal="true"
      tabindex="-1"
      @click.self="close"
      @mousemove="showCloseTransient"
    >
      <video
        v-if="current && current.source === TRAILER_SOURCE.EMBY"
        :key="current.url"
        :src="current.url"
        autoplay
        controls
        playsinline
        class="pt-tlb-media"
        @error="giveWay"
      />
      <iframe
        v-else-if="iframeSrc"
        ref="frameRef"
        :key="iframeSrc"
        :src="iframeSrc"
        frameborder="0"
        allow="autoplay; encrypted-media; fullscreen"
        sandbox="allow-scripts allow-same-origin allow-presentation"
        class="pt-tlb-media"
        @load="askForNews"
      />
      <div v-if="isWaiting" class="pt-tlb-wait"><MkSpinner /></div>

      <button v-if="hasAlternatives" v-show="closeVisible" class="pt-tlb-alt" @click="cycle">
        <SkipForward :size="18" :stroke-width="2.5" />
        {{ $t('portal.detail.tryAnotherTrailer') }}
      </button>

      <button
        v-show="closeVisible"
        ref="closeBtnRef"
        class="pt-tlb-close"
        :aria-label="$t('common.close')"
        @click="close"
      >
        <X :size="22" :stroke-width="2.5" />
      </button>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, toRef } from 'vue'
import { useI18n } from 'vue-i18n'
import MkSpinner from '@/components/common/MkSpinner.vue'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { useToast } from '@/composables/useToast'
import { useTrailerPlayer } from '@/composables/portal/useTrailerPlayer'
import { TOAST_TYPE } from '@/constants/toast'
import { TRAILER_SOURCE } from '@/constants/trailers'
import { SkipForward, X } from 'lucide-vue-next'

const props = defineProps({
  // Every trailer of the title, the best first (useTrailer).
  trailers: { type: Array, required: true },
})
const emit = defineEmits(['close'])

const { t } = useI18n()
const { showToast } = useToast()
const frameRef = ref(null)
const { current, iframeSrc, isWaiting, hasAlternatives, cycle, giveWay, askForNews } =
  useTrailerPlayer(toRef(props, 'trailers'), frameRef, () => {
    showToast(t('portal.detail.noTrailerPlays'), TOAST_TYPE.WARN)
    close()
  })

// The close button is visible at mount (a 2.5s hide timer is armed in
// onMounted) and reappears for a few seconds every time the user moves
// the mouse — exactly like a fullscreen player.
const closeVisible = ref(true)
const panelRef = ref(null)
const closeBtnRef = ref(null)
let hideTimer = null

function showCloseTransient() {
  closeVisible.value = true
  if (hideTimer) clearTimeout(hideTimer)
  hideTimer = setTimeout(() => {
    closeVisible.value = false
  }, 2500)
}

function close() {
  emit('close')
}

onMounted(() => {
  // Lock body scroll while the lightbox is open.
  document.body.style.overflow = 'hidden'
  showCloseTransient()
})

onBeforeUnmount(() => {
  document.body.style.overflow = ''
  if (hideTimer) clearTimeout(hideTimer)
})

useFocusTrap({
  active: ref(true),
  containerRef: panelRef,
  initialFocusRef: closeBtnRef,
  onEscape: close,
})
</script>

<style scoped>
.pt-tlb {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background: #000;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: default;
}
.pt-tlb-media {
  width: 100vw;
  height: 100vh;
  max-width: 100vw;
  max-height: 100vh;
  border: none;
  background: #000;
  /* contain so we never crop the trailer in fullscreen — letterboxing
     is acceptable here, the goal is to see the whole image. */
  object-fit: contain;
}
/* Over the video, under the buttons. */
.pt-tlb-wait {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  background: #000;
}
.pt-tlb-close {
  position: fixed;
  top: 1.25rem;
  left: 50%;
  transform: translateX(-50%);
  width: 48px;
  height: 48px;
  border-radius: var(--portal-radius-circle);
  border: 1px solid rgb(255, 255, 255, 0.4);
  background: rgb(0, 0, 0, 0.55);
  backdrop-filter: var(--portal-blur-xs);
  color: var(--portal-text-primary);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition:
    opacity var(--portal-dur-base) ease,
    transform var(--portal-dur-base) ease;
}
@media (hover: hover) {
  .pt-tlb-close:hover {
    background: rgb(0, 0, 0, 0.8);
    transform: translateX(-50%) scale(1.08);
  }
}
/* "Try another" — same glass chrome as the close button (so the lightbox
   controls stay visually consistent). Top-left, out of the way of the
   centred close button. */
.pt-tlb-alt {
  position: fixed;
  top: 1.25rem;
  left: 1.25rem;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 44px;
  padding: 0.5rem 0.9rem;
  border-radius: var(--portal-radius-pill);
  border: 1px solid rgb(255, 255, 255, 0.4);
  background: rgb(0, 0, 0, 0.55);
  backdrop-filter: var(--portal-blur-xs);
  color: var(--portal-text-primary);
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-bold);
  cursor: pointer;
  transition:
    opacity var(--portal-dur-base) ease,
    background var(--portal-dur-base) ease;
}
@media (hover: hover) {
  .pt-tlb-alt:hover {
    background: rgb(0, 0, 0, 0.8);
  }
}
</style>
