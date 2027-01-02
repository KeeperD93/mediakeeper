<template>
  <!-- The last line of a news item: « Read more » on the left, the thumb in the corner. -->
  <div ref="footRef" class="nre-foot">
    <div v-if="$slots.default" class="nre-lead"><slot /></div>
    <!-- Over: what is left to read is how many there were. -->
    <ul v-if="over && left.length" class="nre-over" :aria-label="$t('portal.news.reactions.title')">
      <li v-for="one in left" :key="one">
        <NewsSmiley :smiley="one" :reactions="reactions" over />
      </li>
    </ul>
    <!-- From the corner to the left, as the smileys unfold: the keyboard goes the same way. -->
    <template v-if="reactions && !over">
      <div class="nre" role="group" :aria-label="$t('portal.news.reactions.react')">
        <NewsSmiley
          v-for="one in inCorner"
          :key="one"
          :smiley="one"
          :reactions="reactions"
          @click="press(one, $event)"
        />
        <button
          ref="arrowRef"
          type="button"
          class="nre-arrow"
          :class="{ 'nre-arrow--open': isOpen }"
          :aria-expanded="isOpen ? 'true' : 'false'"
          :aria-label="$t(arrowKey)"
          :title="$t(arrowKey)"
          @click="toggle"
        >
          <ChevronLeft class="nre-chevron" :size="18" aria-hidden="true" />
        </button>
        <!-- The colour of a button says it to the others. Always there: a region that appears
             with its text is not read out. -->
        <span class="sr-only" role="status">
          <template v-if="hasChanged">
            {{
              mine
                ? $t('portal.news.reactions.saved', {
                    name: $t(`portal.news.reactions.names.${mine}`),
                  })
                : $t('portal.news.reactions.removed')
            }}
          </template>
        </span>
      </div>
      <div
        v-if="isOpen"
        ref="moreRef"
        class="nre-more"
        role="group"
        :aria-label="$t('portal.news.reactions.more')"
      >
        <NewsSmiley
          v-for="one in others"
          :key="one"
          :smiley="one"
          :reactions="reactions"
          @click="press(one, $event)"
        />
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { ChevronLeft } from 'lucide-vue-next'
import { NEWS_DOUBLE_PRESS_MS, NEWS_REACTION_SMILEY } from '@/constants/newsActivity'
import NewsSmiley from './NewsSmiley.vue'

const [THUMB, ...OTHERS] = Object.keys(NEWS_REACTION_SMILEY)

const props = defineProps({
  /**
   * How many of each (`counts`), and the one of the reader (`mine`). None where an administrator
   * cut them.
   */
  reactions: { type: Object, default: null },
  over: { type: Boolean, default: false },
})
// The smiley to leave, or null to take it back.
const emit = defineEmits(['react'])

const isOpen = ref(false)
const footRef = ref(null)
const arrowRef = ref(null)
const moreRef = ref(null)
const hasChanged = ref(false)

const mine = computed(() => props.reactions?.mine ?? null)
const left = computed(() =>
  Object.keys(NEWS_REACTION_SMILEY).filter(one => props.reactions?.counts[one]),
)
// The choice of the reader never goes behind the arrow.
const inCorner = computed(() => [THUMB, ...OTHERS.filter(one => one === mine.value)])
const others = computed(() => OTHERS.filter(one => one !== mine.value))
const arrowKey = computed(() =>
  isOpen.value ? 'portal.news.reactions.less' : 'portal.news.reactions.more',
)

async function toggle() {
  isOpen.value = !isOpen.value
  await nextTick()
  // On a phone, their line may open past the edge of the window.
  moreRef.value?.scrollIntoView?.({ block: 'nearest' })
}

let last = { one: null, at: 0 }

/**
 * The second half of a double click would take back what the first one left. A mouse counts its
 * clicks in `detail`; a finger may not; the keyboard sends 0, each key pressed on purpose.
 */
function press(one, { detail, timeStamp: at }) {
  const isSecond =
    detail > 1 || (detail === 1 && one === last.one && at - last.at < NEWS_DOUBLE_PRESS_MS)
  last = { one, at }
  if (!isSecond) emit('react', one === mine.value ? null : one)
}

watch(mine, async chosen => {
  hasChanged.value = true
  const { activeElement } = document
  const held = footRef.value?.contains(activeElement) ? activeElement.dataset.smiley : null
  if (chosen) isOpen.value = false
  if (!held) return
  // The smiley under the keyboard changed place, or went behind the arrow: the keyboard follows.
  await nextTick()
  const button = footRef.value?.querySelector(`[data-smiley="${held}"]`) ?? arrowRef.value
  button?.focus()
})
</script>

<style scoped>
.nre-foot {
  container: nre / inline-size;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
}
/* What the left starts after, `--nre-indent`, gives way before the corner goes down a line. */
.nre-lead {
  display: flex;
  flex: 1;
  min-width: min-content;
  white-space: nowrap;
}
.nre-lead::before {
  flex: 0 1 var(--nre-indent, 0);
  content: '';
}
.nre {
  position: relative; /* holds its sr-only text */
  display: flex;
  flex-direction: row-reverse;
  gap: var(--portal-space-1);
  margin-left: auto;
}
/* As close to the bubble on its right as two bubbles are: what a thumb needs reaches out on the
 * left, over nothing. */
.nre-arrow {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  box-sizing: border-box;
  min-width: var(--portal-touch-target);
  min-height: var(--portal-touch-target);
  margin-right: calc(-1 * var(--portal-space-1));
  padding: 0 var(--portal-space-1);
  border: none;
  border-radius: var(--portal-radius-sm);
  background: none;
  color: var(--portal-text-secondary-solid);
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.nre-arrow:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: calc(-1 * var(--portal-focus-ring-offset));
}
/* Its empty sides hang out of the button, and take no click from what is there. */
.nre-chevron {
  flex: none;
  margin-inline: calc(-1 * var(--portal-space-1-5));
  pointer-events: none;
  transition: transform var(--portal-dur-base) var(--portal-ease-emphasis);
}
.nre-arrow--open .nre-chevron {
  transform: rotate(180deg);
}
/* On a line of their own where the first one is too short: the thumb stays where it was. */
.nre-more {
  display: flex;
  flex: 0 0 100%;
  flex-flow: row-reverse wrap;
  gap: 0 var(--portal-space-1);
  animation: nre-unfold var(--portal-dur-base) var(--portal-ease-emphasis);
}
.nre-over {
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-1);
  margin: 0;
  padding: var(--portal-space-1) 0;
  list-style: none;
}
.nre-over > li {
  display: flex;
}
.nre-lead + .nre-over {
  align-self: center;
  margin-left: var(--portal-space-3);
}
/* On the line of the thumb where it is long enough, the arrow between two bubbles: a finger would
 * miss it there, so a touch screen keeps the two lines. As wide folded as open: a second click in
 * the same place folds them, and never falls on a smiley. */
@media not (pointer: coarse) {
  @container nre (min-width: 480px) {
    .nre-lead {
      flex: none;
    }
    .nre-lead::before {
      flex: none;
      width: var(--nre-indent, 0);
    }
    .nre {
      order: 1;
    }
    .nre-more {
      flex: 1 1 0;
      min-width: 0;
    }
    .nre-arrow {
      min-width: var(--portal-space-6);
    }
  }
}
@media (hover: hover) {
  .nre-arrow:hover {
    color: var(--portal-text-primary-solid);
  }
}
@media (prefers-reduced-motion: reduce) {
  .nre-chevron {
    transition: none;
  }
  .nre-more {
    animation: none;
  }
}
@keyframes nre-unfold {
  from {
    opacity: 0;
    transform: translateX(var(--portal-space-4));
  }
}
</style>
