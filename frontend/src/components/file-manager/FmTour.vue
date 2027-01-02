<template>
  <Teleport to="body">
    <div class="fm-tour">
      <div v-if="light" class="fm-tour-light" :style="light" />
      <section
        ref="bubble"
        class="fm-tour-bubble"
        :class="{ 'fm-tour-bubble--middle': !light }"
        :style="place"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="textId"
        tabindex="-1"
      >
        <h2 :id="titleId">{{ $t(`fileManager.tour.${step}.title`) }}</h2>
        <p :id="textId" aria-live="polite">{{ $t(`fileManager.tour.${step}.text`) }}</p>
        <footer>
          <small>{{ $t('fileManager.tour.at', { n: at + 1, total: TOUR_STEPS.length }) }}</small>
          <MkButton variant="ghost" size="sm" @click="emit('close')">
            {{ $t(isLast ? 'common.close' : 'fileManager.tour.skip') }}
          </MkButton>
          <MkButton v-if="at" variant="ghost" size="sm" @click="go(-1)">
            {{ $t('fileManager.tour.previous') }}
          </MkButton>
          <MkButton v-if="!isLast" ref="next" size="sm" @click="go(1)">
            {{ $t('fileManager.tour.next') }}
          </MkButton>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, useId } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import { useSideKeys } from '@/composables/file-manager/useSideKeys'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { TOUR_STEPS } from '@/constants/fileManager'
import { rootZoom } from '@/utils/zoom'

/** Bubbles that show the page one part after the other. A part that is not there now is told all the same. */
const emit = defineEmits(['close'])
const GAP = 12
const titleId = useId()
const textId = useId()
const bubble = ref(null)
const at = ref(0)
const step = computed(() => TOUR_STEPS[at.value])
const isLast = computed(() => at.value === TOUR_STEPS.length - 1)
useFocusTrap({ active: ref(true), containerRef: bubble, onEscape: () => emit('close') })

// Where the part is, and where the bubble goes: in pixels of the page, whatever its zoom.
const light = ref(null)
const place = ref({})
const px = value => `${value / rootZoom()}px`

async function look() {
  await nextTick()
  const part = document.querySelector(`[data-tour="${step.value}"]`)?.getBoundingClientRect()
  if (!part?.width || !part.height) {
    light.value = null
    place.value = {}
    return
  }
  light.value = {
    top: px(part.top),
    left: px(part.left),
    width: px(part.width),
    height: px(part.height),
  }
  await nextTick()
  const own = bubble.value?.getBoundingClientRect()
  if (!own) return
  const { innerWidth, innerHeight } = window
  const below = part.bottom + GAP
  const above = part.top - own.height - GAP
  // Beside the part when there is room, else over the end of it: always whole on the screen.
  const fits = below + own.height <= innerHeight ? below : above
  const top = fits >= GAP ? fits : innerHeight - own.height - GAP
  const left = Math.min(part.left + GAP, innerWidth - own.width - GAP)
  place.value = { top: px(top), left: px(Math.max(GAP, left)) }
}

function go(by) {
  const to = at.value + by
  if (to < 0 || to >= TOUR_STEPS.length) return
  at.value = to
  look()
}

useSideKeys(go)

onMounted(() => {
  look()
  window.addEventListener('resize', look)
})
onUnmounted(() => window.removeEventListener('resize', look))
</script>

<style scoped>
.fm-tour {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
}

.fm-tour:not(:has(.fm-tour-light)) {
  background: var(--overlay-backdrop);
}

/* Everything but the part that is told goes dark. */
.fm-tour-light {
  position: fixed;
  border-radius: var(--radius-card);
  outline: 2px solid var(--accent-400);
  outline-offset: 4px;
  box-shadow: 0 0 0 200vmax var(--overlay-backdrop);
  transition:
    top var(--duration-base),
    left var(--duration-base),
    width var(--duration-base),
    height var(--duration-base);
}

.fm-tour-bubble {
  position: fixed;
  width: min(380px, calc(100vw - 2 * var(--space-4)));
  padding: var(--space-4) var(--space-5);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  background: var(--overlay-bg);
  border: 1px solid var(--accent-400);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-modal);
}

.fm-tour-bubble--middle {
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
}

.fm-tour-bubble h2 {
  margin: 0 0 var(--space-2);
  color: var(--text-primary);
  font-size: var(--text-md);
  font-weight: var(--font-bold);
}

.fm-tour-bubble p {
  margin: 0 0 var(--space-4);
}

.fm-tour-bubble footer {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.fm-tour-bubble small {
  flex: 1;
  color: var(--text-muted);
}

@media (prefers-reduced-motion: reduce) {
  .fm-tour-light {
    transition: none;
  }
}
</style>
