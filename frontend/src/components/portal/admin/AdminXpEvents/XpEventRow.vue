<template>
  <div class="pt-xp-row" :class="{ 'pt-xp-row--active': ev.is_active }">
    <span
      class="pt-xp-status"
      :class="{ 'pt-xp-status--on': ev.is_active }"
      role="img"
      :aria-label="$t(`portal.admin.xpEvents.${status}`)"
      :title="$t(`portal.admin.xpEvents.${status}`)"
    >
      ●
    </span>
    <span class="pt-xp-mult">×{{ ev.multiplier }}</span>
    <div class="pt-xp-info">
      <div class="pt-xp-name">{{ ev.name }}</div>
      <div class="pt-xp-dates">{{ formatDate(ev.starts_at) }} → {{ formatDate(ev.ends_at) }}</div>
      <div v-if="eventLibraries.length" class="pt-xp-filters">
        <span
          v-for="lib in eventLibraries"
          :key="lib.id"
          class="pt-xp-filter pt-xp-filter--library"
          :title="$t('portal.admin.xpEvents.libraries')"
        >
          {{ lib.name || $t('portal.admin.xpEvents.libraryGone') }}
        </span>
      </div>
      <div v-if="eventActions.length" class="pt-xp-filters">
        <span
          v-for="action in eventActions"
          :key="action.id"
          class="pt-xp-filter"
          :class="{ 'pt-xp-filter--unpaid': !action.pays }"
        >
          {{ $t(`portal.admin.xpEvents.actions.${action.id}`, action.id) }}
          <template v-if="!action.pays">· {{ $t('portal.admin.xpEvents.paysNothing') }}</template>
        </span>
      </div>
    </div>
    <button
      type="button"
      class="pt-icon-btn mk-touch-mobile"
      :title="$t('common.edit')"
      :aria-label="$t('common.edit')"
      @click="$emit('edit', ev)"
    >
      <Pencil :size="14" />
    </button>
    <button
      type="button"
      class="pt-icon-btn pt-icon-btn--danger mk-touch-mobile"
      :title="$t('common.delete')"
      :aria-label="$t('common.delete')"
      @click="$emit('remove', ev.id)"
    >
      <Trash2 :size="14" />
    </button>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { Pencil, Trash2 } from 'lucide-vue-next'
import { XP_ACTIONS } from '@/constants/xpActions'
import { actionsOfXpEvent } from '@/utils/portal/xpEventActions'

const props = defineProps({
  ev: { type: Object, required: true },
  formatDate: { type: Function, required: true },
  // The name of each known library, by Emby id; one missing was dropped from the media server.
  libraryNames: { type: Object, default: () => ({}) },
})
defineEmits(['edit', 'remove'])

const status = computed(() => {
  if (props.ev.is_active) return 'active'
  return props.ev.enabled ? 'scheduled' : 'disabled'
})
const eventActions = computed(() =>
  actionsOfXpEvent(props.ev).map(id => ({ id, pays: XP_ACTIONS.includes(id) })),
)
const eventLibraries = computed(() =>
  (props.ev.title_criteria?.libraries || []).map(id => ({ id, name: props.libraryNames[id] })),
)
</script>

<style scoped>
.pt-xp-row {
  display: grid;
  grid-template-columns: auto auto 1fr auto auto;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 0.5rem;
  border-bottom: 1px solid var(--border);
}
.pt-xp-row--active {
  background: rgb(var(--accent-rgb), 0.06);
}
.pt-xp-status {
  font-size: var(--text-md);
  color: var(--text-muted);
}
.pt-xp-status--on {
  color: var(--color-success);
  text-shadow: 0 0 6px rgb(var(--color-success-rgb), 0.5);
}
.pt-xp-mult {
  font-weight: var(--font-extrabold);
  font-size: var(--text-base);
  color: var(--accent-300);
  font-family: var(--font-system);
  min-width: 40px;
}
.pt-xp-info {
  min-width: 0;
}
.pt-xp-name {
  font-weight: var(--font-bold);
  color: var(--text-primary);
  font-size: var(--text-base);
}
.pt-xp-dates {
  font-size: var(--text-2xs);
  color: var(--text-muted);
  display: flex;
  gap: 0.5rem;
  align-items: center;
  flex-wrap: wrap;
}
.pt-xp-filters {
  grid-column: 3;
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  margin-top: 0.25rem;
}
.pt-xp-filter {
  background: rgb(var(--accent-rgb), 0.12);
  color: var(--accent-300);
  padding: 1px 6px;
  border-radius: var(--radius-sm);
  font-size: var(--text-2xs);
  font-weight: var(--font-medium);
}
.pt-xp-filter--library {
  background: var(--bg-tertiary);
  color: var(--text-secondary);
}
.pt-xp-filter--unpaid {
  background: rgb(var(--color-warning-rgb), 0.12);
  color: var(--color-warning);
}
.pt-icon-btn {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  font-size: var(--text-md);
  padding: 0.25rem 0.5rem;
  border-radius: var(--radius-sm);
}
@media (hover: hover) {
  .pt-icon-btn:hover {
    background: var(--bg-tertiary);
    color: var(--text-primary);
  }
  .pt-icon-btn--danger:hover {
    color: var(--color-error);
  }
}
</style>
