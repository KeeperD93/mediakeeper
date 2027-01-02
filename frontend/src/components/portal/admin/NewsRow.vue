<template>
  <div class="pt-news-row">
    <div class="pt-news-line">
      <span class="pt-news-badge-mini" :class="`pt-badge--${item.type}`">
        {{ $t(`portal.news.types.${item.type}`) }}
      </span>
      <span class="pt-news-title">{{ item.title }}</span>
      <span v-if="item.pinned" class="pt-news-schedule pt-news-schedule--pinned">
        {{ $t('portal.admin.news.pinnedBadge') }}
      </span>
      <span v-if="state" class="pt-news-schedule" :class="`pt-news-schedule--${state}`">
        {{ $t(`portal.admin.news.${state}Badge`) }}
      </span>
      <span class="pt-news-date">{{ localizedDate(new Date(item.created_at)) }}</span>
      <span class="pt-news-buttons">
        <button
          class="pt-icon-btn pt-icon-btn--edit mk-touch-mobile"
          type="button"
          :title="$t('portal.admin.news.editButton')"
          :aria-label="$t('portal.admin.news.editButton')"
          @click="$emit('edit')"
        >
          <Pencil :size="16" :stroke-width="2.5" />
        </button>
        <button
          class="pt-icon-btn pt-icon-btn--danger mk-touch-mobile"
          type="button"
          :title="$t('portal.admin.news.deleteButton')"
          :aria-label="$t('portal.admin.news.deleteButton')"
          @click="$emit('remove')"
        >
          <Trash2 :size="16" :stroke-width="2.5" />
        </button>
      </span>
    </div>

    <!-- Nothing to count before it comes out, unless it was put off. -->
    <div v-if="stats && (stats.seen || state !== NEWS_STATE.SCHEDULED)" class="pt-news-numbers">
      <span>{{ views }}</span>
      <!-- A short text has nothing to open. -->
      <span v-if="stats.opens || hasMore">{{ openings }}</span>
      <ul v-if="smileys.length" class="pt-news-smileys" :aria-label="reactions">
        <li v-for="[name, n] in smileys" :key="name">
          <span aria-hidden="true">{{ NEWS_REACTION_SMILEY[name] }}</span>
          <span class="sr-only">{{ $t(`portal.news.reactions.names.${name}`) }}</span>
          {{ localizedNumber(n) }}
        </li>
      </ul>
      <span v-if="!item.reactions_enabled">{{ $t('portal.admin.news.stats.cut') }}</span>
      <MkButton
        v-if="stats.seen"
        variant="ghost"
        size="sm"
        class="mk-touch-mobile"
        :aria-expanded="isOpen ? 'true' : 'false'"
        :aria-controls="panelId"
        @click="isOpen = !isOpen"
      >
        {{ $t(`portal.admin.news.stats.${isOpen ? 'hide' : 'show'}`) }}
      </MkButton>
    </div>
    <div v-if="isOpen" :id="panelId" class="pt-news-panel">
      <NewsAudience
        :news-id="item.id"
        :stats="stats"
        :counted-from-start="item.counted_from_start"
        @counted="$emit('counted', $event)"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Pencil, Trash2 } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import NewsAudience from '@/components/portal/admin/NewsAudience.vue'
import { NEWS_AUDIENCE, NEWS_REACTION_SMILEY, NEWS_STATE } from '@/constants/newsActivity'
import { localizedDate } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'
import { newsParts } from '@/utils/portal/newsContent'
import { newsState, reactionsOf } from '@/utils/portal/newsStats'

const props = defineProps({
  item: { type: Object, required: true },
})
defineEmits(['edit', 'remove', 'counted'])

const { t } = useI18n()
const panelId = useId()
const isOpen = ref(false)
const stats = computed(() => props.item.stats)
const state = computed(() => newsState(props.item))
const hasMore = computed(() => Boolean(newsParts(props.item.content).rest))
const smileys = computed(() =>
  Object.keys(NEWS_REACTION_SMILEY)
    .filter(name => stats.value.reactions[name])
    .map(name => [name, stats.value.reactions[name]]),
)

const count = (key, n) => t(`portal.admin.news.stats.${key}`, { n: localizedNumber(n) }, n)
// Out before the numbers were: none counted does not mean none.
const none = (key, kind) =>
  props.item.counted_from_start ? count(key, 0) : t(`portal.admin.news.uncounted.${kind}`)
const views = computed(() => {
  const { seen } = stats.value
  return seen ? count('seen', seen) : none('seen', NEWS_AUDIENCE.SEEN)
})
const openings = computed(() => {
  const { opens, opened } = stats.value
  if (!opens) return none('opens', NEWS_AUDIENCE.OPENED)
  return `${count('opens', opens)} ${count('openers', opened)}`
})
const reactions = computed(() => count('reactions', reactionsOf(stats.value)))
</script>

<style scoped>
.pt-news-row {
  padding: 0.55rem 0.5rem;
  border-bottom: 1px solid var(--border);
}
.pt-news-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-3);
}
.pt-news-badge-mini {
  font-size: var(--text-2xs);
  font-weight: var(--font-bold);
  text-transform: uppercase;
  padding: 0.1rem 0.4rem;
  border-radius: var(--radius-sm);
}
.pt-badge--announcement {
  background: rgb(var(--accent-rgb), 0.2);
  color: var(--accent-300);
}
.pt-badge--additions {
  background: rgb(var(--color-success-rgb), 0.2);
  color: var(--color-success);
}
.pt-badge--maintenance {
  background: rgb(var(--color-warning-rgb), 0.2);
  color: var(--color-warning);
}
.pt-badge--event {
  background: rgb(var(--color-premium-rgb), 0.2);
  color: var(--color-premium-light);
}
.pt-badge--other {
  background: var(--bg-tertiary);
  color: var(--text-muted);
}
/* On a phone, the title and the buttons, then the badges: side by side, a word a line. */
.pt-news-title {
  flex: 1 1 calc(100% - 2 * var(--touch-target) - var(--space-8));
  order: -2;
  overflow-wrap: anywhere;
  font-weight: var(--font-medium);
  color: var(--text-primary);
  font-size: var(--text-base);
}
.pt-news-schedule {
  font-size: var(--text-2xs);
  font-weight: var(--font-bold);
  text-transform: uppercase;
  letter-spacing: var(--tracking-widest);
  padding: 0.1rem 0.4rem;
  border-radius: var(--radius-sm);
}
.pt-news-schedule--scheduled {
  background: rgb(var(--accent-rgb), 0.15);
  color: var(--accent-300);
}
.pt-news-schedule--pinned {
  background: rgb(var(--color-premium-rgb), 0.2);
  color: var(--color-premium-light);
}
.pt-news-schedule--expired {
  background: var(--bg-tertiary);
  color: var(--text-faint);
}
.pt-news-buttons {
  display: flex;
  gap: var(--space-2);
  order: -1;
}
.pt-news-date {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.pt-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  color: var(--text-muted);
  cursor: pointer;
  box-shadow: var(--mk-pill-shadow-sm);
  transition:
    color var(--duration-fast) ease,
    background var(--duration-fast) ease;
}
@media (hover: hover) {
  .pt-icon-btn--edit:hover {
    color: var(--accent-300);
  }
  .pt-icon-btn--danger:hover {
    color: var(--color-error);
  }
}
@media (min-width: 768px) {
  .pt-news-title {
    flex: 1 1 0;
    order: 0;
  }
  .pt-news-buttons {
    gap: var(--space-3);
    order: 0;
  }
}
.pt-news-numbers {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-4);
  margin-top: var(--space-1);
  color: var(--text-secondary);
  font-size: var(--text-sm);
}
.pt-news-smileys {
  position: relative; /* holds its sr-only text */
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}
.pt-news-panel {
  max-width: var(--container-default);
  box-sizing: border-box;
  margin-top: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-card);
  background: var(--surface-2);
}
</style>
