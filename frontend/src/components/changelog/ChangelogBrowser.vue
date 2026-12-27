<template>
  <ChangelogTools :browser="browser" />
  <div class="clg-columns" :class="{ 'clg-columns--framed': framed, 'clg-columns--one': !hasMenu }">
    <ChangelogTopics
      v-if="hasMenu"
      ref="menu"
      class="clg-column clg-column--menu"
      :browser="browser"
    />
    <!-- Scrolled on its own, the list has to be reached from the keyboard. -->
    <ChangelogLines
      ref="list"
      class="clg-column clg-column--lines"
      :browser="browser"
      :level="level"
      :tabindex="framed ? 0 : -1"
    />
  </div>
</template>

<script setup>
// The menu of the topics beside their lines; above them on a phone.
import { computed, nextTick, ref, watch } from 'vue'
import ChangelogLines from './ChangelogLines.vue'
import ChangelogTools from './ChangelogTools.vue'
import ChangelogTopics from './ChangelogTopics.vue'

const props = defineProps({
  browser: { type: Object, required: true },
  // Heading level of the topic shown.
  level: { type: Number, required: true },
  // In a window: each column scrolls on its own, when there is the height for it.
  framed: { type: Boolean, default: false },
})

// A version of a few lines has a single topic: « All » says as much.
const hasMenu = computed(() => props.browser.topics.length > 1 || props.browser.todo.length > 0)

// Another list is read from its first line, however far down the one before was.
const menu = ref(null)
const list = ref(null)
watch(
  () => [props.browser.topic, props.browser.side, props.browser.kind],
  async () => {
    await nextTick()
    if (!menu.value || !list.value) return
    list.value.$el.scrollTop = 0
    const [beside, lines] = [menu.value, list.value].map(one => one.$el.getBoundingClientRect())
    const top = beside.right <= lines.left ? beside.top : beside.bottom
    if (lines.top < top - 1) list.value.$el.scrollIntoView()
  },
)
</script>

<style scoped>
@media (min-width: 768px) {
  .clg-columns {
    display: grid;
    grid-template-columns: var(--clg-menu-width) minmax(0, 1fr);
    gap: var(--clg-sp-8);
    padding: 0 var(--clg-edge) calc(var(--clg-sp-8) * 2);
  }
  .clg-columns--one {
    grid-template-columns: minmax(0, 1fr);
  }
  .clg-column {
    --clg-edge: 0;

    padding-top: 0;
  }
  .clg-columns--framed {
    gap: 0;
    padding: 0;
    border-top: var(--clg-line-width) solid var(--clg-line-soft);
  }
  .clg-columns--framed .clg-column--menu {
    --clg-edge: var(--clg-sp-3);

    padding-block: var(--clg-sp-3);
  }
  .clg-columns--framed .clg-column--lines {
    --clg-edge: var(--clg-sp-6);

    min-height: 100%;
    padding-top: var(--clg-sp-5);
    border-left: var(--clg-line-width) solid var(--clg-line-soft);
  }
}
@media (min-width: 768px) and (min-height: 600px) {
  .clg-columns--framed {
    flex: 1;
    min-height: 0;
  }
  .clg-columns--framed .clg-column {
    align-self: stretch;
    min-height: 0;
    max-height: none;
    overflow-y: auto;
  }
}
</style>
