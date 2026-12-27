<template>
  <div class="clg-rail" :class="{ 'clg-rail--before': before, 'clg-rail--after': after }">
    <!-- For the mouse alone: the keyboard walks the versions themselves. -->
    <button type="button" class="clg-turn" tabindex="-1" aria-hidden="true" @click="turn(-1)">
      <ChevronLeft :size="16" />
    </button>
    <div
      ref="row"
      class="clg-versions"
      role="radiogroup"
      :aria-label="$t('changelog.versionsLabel')"
      @scroll.passive="measure"
      @keydown="onKeydown"
    >
      <button
        v-for="({ version, date }, n) in versions"
        :key="version"
        type="button"
        class="clg-pick"
        role="radio"
        :aria-checked="n === modelValue"
        :tabindex="n === modelValue ? 0 : -1"
        @click="emit('update:modelValue', n)"
      >
        {{ version }}
        <small>{{ dayOf(date) }}</small>
      </button>
    </div>
    <button type="button" class="clg-turn" tabindex="-1" aria-hidden="true" @click="turn(1)">
      <ChevronRight :size="16" />
    </button>
  </div>
</template>

<script setup>
// The versions on one line, the last one first. It fades on the side where more are waiting.
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight } from 'lucide-vue-next'
import { localizedDate } from '@/utils/datetime'

// Part of the line that an arrow moves by: the last version seen stays in sight.
const TURN_SHARE = 0.8
const MOVES = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }

const props = defineProps({
  versions: { type: Array, required: true },
  modelValue: { type: Number, required: true },
})
const emit = defineEmits(['update:modelValue'])

const row = ref(null)
const before = ref(false)
const after = ref(false)

/** The year only when it is not the one of the last version. */
function dayOf(date) {
  const year = date.slice(0, 4) === props.versions[0].date.slice(0, 4) ? undefined : 'numeric'
  return localizedDate(date, { day: 'numeric', month: 'short', year })
}
function measure() {
  const { scrollLeft, clientWidth, scrollWidth } = row.value
  before.value = scrollLeft > 1
  after.value = scrollLeft + clientWidth < scrollWidth - 1
}
function turn(way) {
  row.value.scrollBy({ left: way * row.value.clientWidth * TURN_SHARE })
}
function showPicked() {
  const picked = row.value.children[props.modelValue]
  row.value.scrollTo({ left: picked.offsetLeft - (row.value.clientWidth - picked.offsetWidth) / 2 })
}
async function onKeydown(event) {
  const last = props.versions.length - 1
  const at = { Home: 0, End: last }[event.key] ?? props.modelValue + (MOVES[event.key] ?? 0)
  if (at === props.modelValue || at < 0 || at > last) return
  event.preventDefault()
  emit('update:modelValue', at)
  await nextTick()
  row.value.children[at].focus({ preventScroll: true })
}

watch(
  () => props.modelValue,
  () => nextTick(showPicked),
)
let resized
onMounted(() => {
  measure()
  resized = new ResizeObserver(measure)
  resized.observe(row.value)
})
onBeforeUnmount(() => resized?.disconnect())
</script>

<style scoped>
.clg-rail {
  --clg-fade-before: 0%;
  --clg-fade-after: 0%;

  position: relative;
}
.clg-rail--before {
  --clg-fade-before: calc(var(--clg-sp-8) * 2);
}
.clg-rail--after {
  --clg-fade-after: calc(var(--clg-sp-8) * 2);
}
.clg-versions {
  position: relative;
  display: flex;
  gap: var(--clg-sp-2);
  padding: var(--clg-sp-1) var(--clg-edge);
  overflow-x: auto;
  scrollbar-width: none;
  scroll-behavior: smooth;
  mask: linear-gradient(
    90deg,
    transparent,
    #000 var(--clg-fade-before),
    #000 calc(100% - var(--clg-fade-after)),
    transparent
  );
}
.clg-pick {
  flex: none;
  min-height: var(--clg-touch);
  padding: var(--clg-sp-1) var(--clg-sp-3);
  font-family: inherit;
  font-size: var(--clg-fs-sm);
  font-weight: var(--clg-medium);
  color: var(--clg-text-soft);
  text-align: start;
  cursor: pointer;
  background: var(--clg-fill);
  border: var(--clg-line-width) solid var(--clg-line);
  border-radius: var(--clg-radius-sm);
  transition:
    background var(--clg-fast),
    border-color var(--clg-fast);
}
.clg-pick small {
  display: block;
  font-size: var(--clg-fs-2xs);
  font-weight: var(--clg-regular);
  color: var(--clg-text-muted);
}
.clg-pick[aria-checked='true'] {
  color: var(--clg-text);
  background: rgb(var(--clg-accent-rgb), 0.16);
  border-color: var(--clg-accent);
}
.clg-pick:focus-visible {
  outline: var(--clg-focus);
  outline-offset: calc(var(--clg-focus-offset) * -1);
}

.clg-turn {
  position: absolute;
  top: 50%;
  z-index: 1;
  display: none;
  place-items: center;
  width: var(--clg-touch);
  height: var(--clg-touch);
  color: var(--clg-text);
  cursor: pointer;
  background: var(--clg-raised);
  border: var(--clg-line-width) solid var(--clg-line-strong);
  border-radius: var(--clg-round);
  box-shadow: var(--clg-shadow);
  transform: translateY(-50%) scale(0.8);
  transition: background var(--clg-fast);
}
.clg-turn:first-child {
  left: calc(var(--clg-sp-4) * -1);
}
.clg-turn:last-child {
  right: calc(var(--clg-sp-4) * -1);
}

@media (hover: hover) {
  .clg-pick[aria-checked='false']:hover {
    background: var(--clg-fill-3);
  }
  .clg-turn:hover {
    background: var(--clg-accent-deep);
  }
}
@media (min-width: 768px) {
  .clg-rail {
    margin: 0 var(--clg-edge);
  }
  .clg-versions {
    padding-inline: 0;
  }
  .clg-rail--before .clg-turn:first-child,
  .clg-rail--after .clg-turn:last-child {
    display: grid;
  }
}
@media (prefers-reduced-motion: reduce) {
  .clg-versions {
    scroll-behavior: auto;
  }
  .clg-pick,
  .clg-turn {
    transition: none;
  }
}
</style>
