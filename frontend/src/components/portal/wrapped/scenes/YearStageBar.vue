<template>
  <nav class="yb" :aria-label="$t('portal.wrapped.scenes.bar')">
    <button
      v-for="(title, i) in titles"
      :key="i"
      type="button"
      class="yb-scene"
      :class="{ 'yb-scene--done': i < at, 'yb-scene--now': i === at, 'yb-scene--playing': playing }"
      :aria-label="$t('portal.wrapped.scenes.position', { n: i + 1, total: titles.length, title })"
      :aria-current="i === at ? 'step' : undefined"
      @click="$emit('go', i)"
    >
      <span class="yb-line"><span class="yb-fill" /></span>
    </button>
  </nav>
  <div class="yb-tools">
    <button
      type="button"
      class="yb-tool yb-tool--play"
      :title="playName"
      :aria-label="playName"
      @click="$emit('play')"
    >
      <component :is="playing ? Pause : Play" :size="20" aria-hidden="true" />
    </button>
    <button
      type="button"
      class="yb-tool"
      :title="$t('portal.wrapped.scenes.calm')"
      :aria-label="$t('portal.wrapped.scenes.calm')"
      :aria-pressed="calm"
      @click="$emit('calm')"
    >
      <ZapOff :size="20" aria-hidden="true" />
    </button>
    <button
      type="button"
      class="yb-tool"
      :title="$t('portal.wrapped.scenes.summary')"
      :aria-label="$t('portal.wrapped.scenes.summary')"
      @click="$emit('summary')"
    >
      <LayoutList :size="20" aria-hidden="true" />
    </button>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { LayoutList, Pause, Play, ZapOff } from 'lucide-vue-next'

const props = defineProps({
  // One per scene.
  titles: { type: Array, required: true },
  at: { type: Number, required: true },
  playing: { type: Boolean, default: false },
  calm: { type: Boolean, default: false },
})
defineEmits(['go', 'play', 'calm', 'summary'])

const { t } = useI18n()
const playName = computed(() => t(`portal.wrapped.scenes.${props.playing ? 'pause' : 'play'}`))
</script>

<style scoped>
/* On a phone, the tools are under the thumb, on both sides of the « next » button: the line
   above keeps the whole width, for a finger to pick a scene. Both stand over the scene, that
   comes after them for the keyboard and takes the whole page. */
.yb {
  position: absolute;
  z-index: 1;
  top: env(safe-area-inset-top, 0);
  right: max(var(--portal-space-4), env(safe-area-inset-right, 0px));
  left: max(var(--portal-space-4), env(safe-area-inset-left, 0px));
  display: flex;
  gap: var(--portal-space-1);
}
.yb-scene {
  display: grid;
  flex: 1;
  place-items: center;
  min-width: 0;
  height: var(--portal-touch-target);
  padding: 0;
  cursor: pointer;
  background: none;
  border: 0;
}
.yb-line {
  width: 100%;
  height: 3px;
  overflow: hidden;
  background: var(--portal-year-track);
  border-radius: 3px;
}
.yb-fill {
  display: block;
  width: 100%;
  height: 100%;
  background: var(--portal-year-ink);
  transform: scaleX(0);
  transform-origin: 0 50%;
  transition: transform var(--portal-dur-slower) var(--portal-ease-emphasis);
}
.yb-scene--done .yb-fill,
.yb-scene--now .yb-fill {
  transform: none;
}
.yb-scene--now.yb-scene--playing .yb-fill {
  transition: none;
  animation: yb-fill var(--yst-play) linear both;
}
@keyframes yb-fill {
  from {
    transform: scaleX(0);
  }
}
.yb-tools {
  position: absolute;
  z-index: 1;
  right: max(var(--portal-space-4), env(safe-area-inset-right, 0px));
  bottom: max(var(--portal-space-5), env(safe-area-inset-bottom, 0px));
  left: max(var(--portal-space-4), env(safe-area-inset-left, 0px));
  display: flex;
  gap: var(--portal-space-2);
  pointer-events: none;
}
.yb-tool {
  display: grid;
  place-items: center;
  width: var(--portal-touch-target);
  height: var(--portal-touch-target);
  padding: 0;
  color: var(--portal-year-ink);
  pointer-events: auto;
  cursor: pointer;
  background: var(--portal-year-glass-strong);
  border: 0;
  border-radius: var(--portal-radius-circle);
}
.yb-tool--play {
  margin-right: auto;
}
.yb-tool[aria-pressed='true'] {
  color: var(--portal-year-ink-dark);
  background: var(--portal-year-ink);
}
.yb-scene:focus-visible,
.yb-tool:focus-visible {
  outline: 3px solid var(--portal-year-ink);
  outline-offset: var(--portal-focus-ring-offset);
  border-radius: var(--portal-radius-md);
}
.yb-tool:focus-visible {
  border-radius: var(--portal-radius-circle);
}
@media (hover: hover) {
  .yb-scene:hover .yb-line {
    background: var(--portal-year-ink-soft);
  }
  .yb-tool:not([aria-pressed='true']):hover {
    background: var(--portal-year-track);
  }
}
@media (min-width: 640px) {
  .yb {
    top: max(var(--portal-space-1), env(safe-area-inset-top, 0px));
    /* The three tools, and the air around them. */
    right: calc(
      3 * var(--portal-touch-target) + 2 * var(--portal-space-2) + var(--portal-space-3) +
        max(var(--portal-space-4), env(safe-area-inset-right, 0px))
    );
  }
  .yb-tools {
    top: max(var(--portal-space-1), env(safe-area-inset-top, 0px));
    bottom: auto;
    left: auto;
  }
  .yb-tool--play {
    margin-right: 0;
  }
}
</style>
