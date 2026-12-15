<template>
  <MediaCarousel
    v-if="shown"
    :title="title"
    :items="items.slice(0, MAX_ITEMS)"
    :card-width="cardWidth"
    :title-route="titleRoute"
    @select="$emit('select', $event)"
    @request="$emit('request', $event)"
  />
  <PortalRowSkeleton v-else-if="holdsPlace" ref="holdRef" :card-width="cardWidth" />
</template>

<script setup>
/**
 * One row of the Portal home: its carousel once the titles are there and the
 * row is coming up, the grey frames that hold its exact place until then, and
 * nothing at all once the server has answered with no titles.
 *
 * The home has nine of these. Building them all up front renders 220 cards
 * before the reader can touch anything — the one cost of the loading home that
 * a careful measurement actually finds. A row is built when it comes within a
 * screen of the viewport instead, and the frame it replaces was already the
 * exact size of the row, so nothing moves when it lands.
 */
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import MediaCarousel from '@/components/portal/MediaCarousel.vue'
import PortalRowSkeleton from '@/components/portal/PortalRowSkeleton.vue'

const props = defineProps({
  title: { type: String, required: true },
  items: { type: Array, default: () => [] },
  // True once the server has answered for this row, whatever it brought.
  answered: { type: Boolean, default: false },
  titleRoute: { type: [String, Object], default: null },
  cardWidth: { type: String, default: '185px' },
})

defineEmits(['select', 'request'])

// A row is built one screen before it is reached, so a reader scrolling at a
// normal pace never waits for it.
const ROOT_MARGIN = '100% 0px'
// What a row shows at most, placeholder frames included.
const MAX_ITEMS = 20

// Browsers without IntersectionObserver (and jsdom) build every row at once,
// as the home did before.
const near = ref(typeof IntersectionObserver !== 'function')
const holdRef = ref(null)
let observer = null

const shown = computed(() => near.value && props.items.length > 0)
// A row that came back empty gives its place up, once. A row still waiting —
// or waiting to be built — holds it.
const holdsPlace = computed(() => !props.answered || props.items.length > 0)

function stopWatching() {
  observer?.disconnect()
  observer = null
}

// The frame holding the place is also what tells us the row is coming up. Once
// the row is built there is nothing left to watch: it never goes back. Watched
// after the patch, since that is when a template ref holds its element.
watch(
  holdRef,
  hold => {
    stopWatching()
    const node = hold?.$el
    if (!node || near.value) return
    observer = new IntersectionObserver(
      entries => {
        if (!entries.some(entry => entry.isIntersecting)) return
        near.value = true
        stopWatching()
      },
      { rootMargin: ROOT_MARGIN },
    )
    observer.observe(node)
  },
  { flush: 'post' },
)

onBeforeUnmount(stopWatching)
</script>
