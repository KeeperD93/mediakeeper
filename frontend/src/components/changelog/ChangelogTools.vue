<template>
  <div class="clg-tools">
    <div
      v-if="browser.sideCounts.length"
      class="clg-sides"
      role="group"
      :aria-label="$t('changelog.sidesLabel')"
    >
      <button
        v-for="{ id, count } in browser.sideCounts"
        :key="id"
        type="button"
        class="clg-side"
        :aria-pressed="browser.side === id"
        @click="browser.pickSide(id)"
      >
        <component :is="SIDE_ICONS[id]" :size="14" aria-hidden="true" />
        {{ $t(`changelog.sides.${id}`) }}
        <span class="clg-badge">{{ count }}</span>
      </button>
    </div>
    <label class="clg-search" :class="{ 'clg-search--wide': !browser.sideCounts.length }">
      <Search :size="16" aria-hidden="true" />
      <input
        type="search"
        :value="browser.search"
        :placeholder="$t('changelog.search')"
        :aria-label="$t('changelog.search')"
        @input="browser.find($event.target.value)"
      />
    </label>
  </div>
</template>

<script setup>
// Which side to read, and the words to look for in it.
import { LayoutDashboard, Search, Users } from 'lucide-vue-next'
import { CHANGELOG_SIDE } from '@/constants/changelog'

const SIDE_ICONS = {
  [CHANGELOG_SIDE.ADMIN]: LayoutDashboard,
  [CHANGELOG_SIDE.PORTAL]: Users,
}

defineProps({
  browser: { type: Object, required: true },
})
</script>

<style scoped>
.clg-tools {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: var(--clg-sp-3);
  padding: var(--clg-sp-3) var(--clg-edge);
}
.clg-sides {
  display: flex;
  gap: var(--clg-sp-1);
  padding: var(--clg-sp-1);
  background: var(--clg-fill-2);
  border-radius: var(--clg-radius);
}
.clg-side {
  display: flex;
  flex: 1;
  gap: var(--clg-sp-2);
  align-items: center;
  justify-content: center;
  min-height: var(--clg-touch);
  padding: 0 var(--clg-sp-3);
  font-family: inherit;
  font-size: var(--clg-fs-sm);
  font-weight: var(--clg-medium);
  color: var(--clg-text-muted);
  white-space: nowrap;
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: var(--clg-radius-sm);
  transition:
    background var(--clg-fast),
    color var(--clg-fast);
}
.clg-side[aria-pressed='true'] {
  color: var(--clg-text);
  background: rgb(var(--clg-accent-rgb), 0.24);
}
.clg-side:focus-visible {
  outline: var(--clg-focus);
  outline-offset: var(--clg-focus-offset);
}

.clg-search {
  display: flex;
  gap: var(--clg-sp-2);
  align-items: center;
  min-height: var(--clg-touch);
  padding: 0 var(--clg-sp-3);
  color: var(--clg-text-muted);
  background: var(--clg-fill);
  border: var(--clg-line-width) solid var(--clg-line);
  border-radius: var(--clg-radius-sm);
}
.clg-search:focus-within {
  border-color: var(--clg-accent);
}
.clg-search input {
  flex: 1;
  min-width: 0;
  padding: 0;
  font-family: inherit;
  /* 16px: below, iOS zooms the page in on focus. */
  font-size: var(--clg-fs-md);
  color: var(--clg-text);
  background: none;
  border: 0;
  outline: 0;
}
.clg-search input::placeholder {
  color: var(--clg-text-faint);
}

@media (hover: hover) {
  .clg-side:hover {
    color: var(--clg-text);
  }
}
@media (min-width: 768px) {
  .clg-tools {
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
  }
  .clg-side {
    min-height: 0;
    padding-block: var(--clg-sp-2);
  }
  .clg-search {
    flex: 0 1 calc(var(--clg-menu-width) * 1.5);
    min-height: calc(var(--clg-sp-4) * 2 + var(--clg-sp-1));
  }
  .clg-search--wide {
    flex: 1;
  }
  .clg-search input {
    font-size: var(--clg-fs-sm);
  }
}
@media (prefers-reduced-motion: reduce) {
  .clg-side {
    transition: none;
  }
}
</style>
