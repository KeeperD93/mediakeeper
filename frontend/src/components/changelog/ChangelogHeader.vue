<template>
  <header class="clg-head" :class="{ 'clg-head--page': level === 1 }">
    <span class="clg-owl"><img :src="BRAND_OWL_SRC" alt="" /></span>
    <div class="clg-said">
      <p class="clg-eyebrow">{{ eyebrow }}</p>
      <component :is="`h${level}`" :id="titleId" class="clg-version">
        {{ $t('changelog.version', { version: version.version }) }}
        <span v-if="isLatest" class="clg-latest">{{ $t('changelog.latest') }}</span>
      </component>
      <p class="clg-date">
        {{ localizedDay(version.date) }} ·
        {{ $t('changelog.changes', { n: browser.total }, browser.total) }}
      </p>
    </div>
    <div
      v-if="browser.kindCounts.length"
      class="clg-kinds"
      role="group"
      :aria-label="$t('changelog.kindsLabel')"
    >
      <button
        v-for="{ id, count } in browser.kindCounts"
        :key="id"
        type="button"
        class="clg-count"
        :class="`clg-is-${id}`"
        :aria-pressed="browser.kind === id"
        @click="browser.toggleKind(id)"
      >
        <strong>{{ count }}</strong>
        <span>{{ $t(`changelog.kinds.${id}`) }}</span>
      </button>
    </div>
    <slot />
  </header>
</template>

<script setup>
// Which version, and how much of each kind: a click on a count keeps only its lines.
import { BRAND_OWL_SRC } from '@/constants/brand'
import { localizedDay } from '@/utils/datetime'

defineProps({
  version: { type: Object, required: true },
  browser: { type: Object, required: true },
  eyebrow: { type: String, required: true },
  isLatest: { type: Boolean, default: false },
  // 1: the title of a page, lit across it. 2: the title of a window.
  level: { type: Number, default: 1 },
  titleId: { type: String, default: undefined },
})
</script>

<style scoped>
.clg-head {
  position: relative;
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--clg-sp-3);
  padding: var(--clg-sp-5) var(--clg-edge) var(--clg-sp-4);
  background:
    radial-gradient(90% 220% at 0% 0%, rgb(var(--clg-accent-rgb), 0.34), transparent 62%),
    radial-gradient(
      70% 200% at 100% 0%,
      color-mix(in srgb, var(--clg-brand) 24%, transparent),
      transparent 60%
    );
}
/* On a page the light spreads from edge to edge, from the very top, then fades into it. */
.clg-head--page {
  position: static;
  background: none;
}
.clg-head--page::before {
  position: absolute;
  inset: 0 0 auto;
  z-index: -1;
  height: calc(var(--clg-sp-8) * 8);
  content: '';
  background:
    radial-gradient(60% 100% at 18% 0%, rgb(var(--clg-accent-rgb), 0.3), transparent 70%),
    radial-gradient(
      50% 90% at 88% 0%,
      color-mix(in srgb, var(--clg-brand) 20%, transparent),
      transparent 70%
    );
  pointer-events: none;
}

.clg-owl {
  display: grid;
  flex: none;
  place-items: center;
  width: calc(var(--clg-sp-6) * 2);
  height: calc(var(--clg-sp-6) * 2);
  background: linear-gradient(150deg, var(--clg-brand), var(--clg-accent-deep));
  border: var(--clg-line-width) solid var(--clg-line-strong);
  border-radius: var(--clg-radius);
  box-shadow: 0 var(--clg-sp-2) var(--clg-sp-6) rgb(var(--clg-accent-rgb), 0.4);
}
.clg-owl img {
  width: 70%;
}
.clg-said {
  flex: 1;
  min-width: 0;
}
.clg-eyebrow {
  margin: 0;
  font-size: var(--clg-fs-xs);
  font-weight: var(--clg-bold);
  color: var(--clg-accent-light);
  text-transform: uppercase;
  letter-spacing: var(--clg-caps);
}
.clg-version {
  margin: 0;
  font-size: var(--clg-fs-title);
  font-weight: var(--clg-black);
  line-height: var(--clg-lh-title);
  color: var(--clg-text);
  letter-spacing: var(--clg-tight);
}
.clg-latest {
  display: inline-block;
  padding: 2px var(--clg-sp-2);
  font-size: var(--clg-fs-2xs);
  font-weight: var(--clg-bold);
  color: var(--clg-added);
  vertical-align: middle;
  letter-spacing: 0;
  background: color-mix(in srgb, var(--clg-added) 14%, transparent);
  border-radius: var(--clg-radius-pill);
}
.clg-date {
  margin: 0;
  font-size: var(--clg-fs-sm);
  color: var(--clg-text-muted);
}

.clg-kinds {
  display: flex;
  flex: 1 0 100%;
  gap: var(--clg-sp-2);
}
.clg-count {
  display: flex;
  flex: 1 1 auto;
  gap: var(--clg-sp-1);
  align-items: center;
  justify-content: center;
  min-width: 0;
  min-height: var(--clg-touch);
  padding: var(--clg-sp-1) var(--clg-sp-2);
  font-family: inherit;
  color: var(--clg-text-muted);
  cursor: pointer;
  background: var(--clg-fill-2);
  border: var(--clg-line-width) solid var(--clg-line);
  border-radius: var(--clg-radius);
  transition:
    background var(--clg-fast),
    border-color var(--clg-fast);
}
.clg-count strong {
  font-size: var(--clg-fs-sm);
  font-weight: var(--clg-bold);
  font-variant-numeric: tabular-nums;
  color: var(--clg-kind);
}
.clg-count span {
  font-size: var(--clg-fs-2xs);
}
.clg-count[aria-pressed='true'] {
  background: color-mix(in srgb, var(--clg-kind) 12%, transparent);
  border-color: var(--clg-kind);
}
.clg-count:focus-visible {
  outline: var(--clg-focus);
  outline-offset: var(--clg-focus-offset);
}
@media (hover: hover) {
  .clg-count[aria-pressed='false']:hover {
    background: var(--clg-fill-3);
  }
}

@media (min-width: 768px) {
  .clg-head {
    flex-wrap: nowrap;
    gap: var(--clg-sp-5);
    padding-block: var(--clg-sp-6);
  }
  .clg-head--page {
    padding-block: var(--clg-sp-8);
  }
  .clg-owl {
    width: calc(var(--clg-sp-8) * 2);
    height: calc(var(--clg-sp-8) * 2);
  }
  .clg-kinds {
    flex: none;
  }
  .clg-count {
    flex-direction: column;
    align-items: flex-start;
    min-width: calc(var(--clg-sp-8) * 3);
    padding: var(--clg-sp-3);
  }
  .clg-count strong {
    font-size: var(--clg-fs-lg);
    line-height: var(--clg-lh-title);
  }
  .clg-count span {
    font-size: var(--clg-fs-xs);
  }
}
@media (prefers-reduced-motion: reduce) {
  .clg-count {
    transition: none;
  }
}
</style>
