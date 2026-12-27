<template>
  <nav ref="menu" class="clg-menu" :aria-label="$t('changelog.topicsLabel')">
    <button
      v-for="{ id, icon, count } in entries"
      :key="id"
      type="button"
      class="clg-topic"
      :class="{
        'clg-topic--todo': id === TOPIC_TODO,
        'clg-topic--all': id === TOPIC_ALL,
        'clg-topic--none': !count,
      }"
      :disabled="!count"
      :aria-current="isPicked(id) ? 'true' : undefined"
      @click="browser.pickTopic(id)"
    >
      <component :is="icon" :size="16" aria-hidden="true" />
      <span class="clg-topic-name">{{ $t(`changelog.topics.${id}`) }}</span>
      <span class="clg-badge">{{ count }}</span>
    </button>
  </nav>
</template>

<script setup>
// The menu of a side: what is to do, everything, then each topic. On a phone, one line to slide.
import { computed, nextTick, ref, watch } from 'vue'
import {
  Bell,
  Captions,
  ChartColumn,
  ClipboardCheck,
  Film,
  House,
  KeyRound,
  Layers,
  LifeBuoy,
  List,
  MessageSquare,
  Palette,
  Popcorn,
  Settings,
  Shapes,
  Shield,
  Ticket,
  TriangleAlert,
  Trophy,
  User,
  Users,
} from 'lucide-vue-next'
import { TOPIC_ALL, TOPIC_FALLBACK, TOPIC_OTHERS, TOPIC_TODO } from '@/constants/changelog'

const TOPIC_ICONS = {
  stats: ChartColumn,
  watchlist: ClipboardCheck,
  library: Film,
  subtitles: Captions,
  notifications: Bell,
  portal: MessageSquare,
  users: Users,
  security: Shield,
  system: Settings,
  home: House,
  titles: Ticket,
  nights: Popcorn,
  lists: List,
  trophies: Trophy,
  profile: User,
  account: KeyRound,
  help: LifeBuoy,
  [TOPIC_FALLBACK]: Palette,
  [TOPIC_OTHERS]: Shapes,
}

const props = defineProps({
  browser: { type: Object, required: true },
})

const entries = computed(() => {
  const { todo, all, topics } = props.browser
  return [
    ...(todo.length ? [{ id: TOPIC_TODO, icon: TriangleAlert, count: todo.length }] : []),
    { id: TOPIC_ALL, icon: Layers, count: all },
    ...topics.map(({ id, count }) => ({ id, icon: TOPIC_ICONS[id], count })),
  ]
})
// Narrowed, « All » is no longer what is shown: it is the way back.
const isPicked = id => props.browser.topic === id && !(id === TOPIC_ALL && props.browser.isNarrowed)

const menu = ref(null)
watch(
  () => [props.browser.topic, props.browser.side],
  async () => {
    await nextTick()
    const picked = menu.value?.querySelector('[aria-current]')
    if (!picked || menu.value.scrollWidth <= menu.value.clientWidth) return
    const left = picked.offsetLeft - (menu.value.clientWidth - picked.offsetWidth) / 2
    menu.value.scrollTo({ left })
  },
)
</script>

<style scoped>
.clg-menu {
  position: sticky;
  top: var(--clg-stick);
  z-index: 1;
  display: flex;
  gap: var(--clg-sp-1);
  padding: var(--clg-sp-2) var(--clg-edge);
  overflow-x: auto;
  background: var(--clg-page);
  scrollbar-width: none;
  scroll-behavior: smooth;
}
.clg-topic {
  position: relative;
  display: flex;
  flex: none;
  gap: var(--clg-sp-2);
  align-items: center;
  min-height: var(--clg-touch);
  padding: 0 var(--clg-sp-3);
  font-family: inherit;
  font-size: var(--clg-fs-sm);
  font-weight: var(--clg-regular);
  color: var(--clg-text-muted);
  text-align: start;
  white-space: nowrap;
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: var(--clg-radius-sm);
  transition:
    background var(--clg-fast),
    color var(--clg-fast);
}
.clg-topic svg {
  flex: none;
}
.clg-topic[aria-current] {
  font-weight: var(--clg-medium);
  color: var(--clg-text);
  background: rgb(var(--clg-accent-rgb), 0.18);
}
.clg-topic--todo,
.clg-topic--todo[aria-current] {
  color: var(--clg-action);
}
.clg-topic--todo[aria-current] {
  background: color-mix(in srgb, var(--clg-action) 12%, transparent);
}
.clg-topic--none {
  cursor: default;
  opacity: var(--clg-disabled);
}
.clg-topic:focus-visible {
  outline: var(--clg-focus);
  outline-offset: calc(var(--clg-focus-offset) * -1);
}
.clg-topic[aria-current] .clg-badge {
  background: rgb(var(--clg-accent-rgb), 0.3);
}
.clg-topic--todo .clg-badge,
.clg-topic--todo[aria-current] .clg-badge {
  color: var(--clg-action);
  background: color-mix(in srgb, var(--clg-action) 16%, transparent);
}

@media (hover: hover) {
  .clg-topic:not(.clg-topic--none, .clg-topic--todo, [aria-current]):hover {
    color: var(--clg-text);
    background: var(--clg-fill-2);
  }
}
@media (min-width: 768px) {
  .clg-menu {
    flex-direction: column;
    gap: 0;
    align-self: start;
    max-height: calc(100vh - var(--clg-stick));
    padding-block: var(--clg-sp-3);
    overflow: hidden auto;
    background: none;
    scrollbar-width: thin;
  }
  .clg-topic {
    min-height: 0;
    padding-block: var(--clg-sp-2);
  }
  /* What leads to the whole, set apart from the topics. */
  .clg-topic--all {
    margin-bottom: calc(var(--clg-sp-2) * 2);
  }
  .clg-topic--all::after {
    position: absolute;
    inset: calc(100% + var(--clg-sp-2)) var(--clg-sp-3) auto;
    content: '';
    border-top: var(--clg-line-width) solid var(--clg-line-soft);
  }
  .clg-topic-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
}
@media (prefers-reduced-motion: reduce) {
  .clg-menu {
    scroll-behavior: auto;
  }
  .clg-topic {
    transition: none;
  }
}
</style>
