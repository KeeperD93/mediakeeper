<template>
  <div class="pt-action-filter" role="group">
    <label class="pt-action-row pt-action-row--all">
      <input type="checkbox" :checked="!selected.length" @change="selectAll" />
      <strong>{{ allLabel }}</strong>
    </label>
    <label
      v-for="item in items"
      :key="item.id"
      class="pt-action-row"
      :class="{ 'pt-action-row--off': item.locked }"
    >
      <input
        type="checkbox"
        :value="item.id"
        :checked="selected.includes(item.id)"
        :disabled="item.locked"
        @change="toggle(item.id, $event.target.checked)"
      />
      <span>{{ item.label }}</span>
      <em v-if="item.note" class="pt-action-note">{{ item.note }}</em>
      <code v-if="item.code" class="pt-action-code">{{ item.code }}</code>
    </label>
  </div>
</template>

<script setup>
// What an XP bonus is limited to: nothing checked means everything counts, which is
// what the first box says.
const selected = defineModel({ type: Array, required: true })
defineProps({
  // [{ id, label, locked?, note?, code? }]
  items: { type: Array, required: true },
  allLabel: { type: String, required: true },
})

function selectAll(event) {
  // Unchecking it means nothing by itself: the browser's own toggle is undone.
  event.target.checked = true
  selected.value = []
}

function toggle(id, checked) {
  const others = selected.value.filter(kept => kept !== id)
  selected.value = checked ? [...others, id] : others
}
</script>

<style scoped>
.pt-action-filter {
  max-height: 220px;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-input);
  background: var(--bg-tertiary);
  padding: 0.4rem 0.5rem;
}
.pt-action-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-height: var(--touch-target);
  margin: 0;
  padding: 0.3rem 0.4rem;
  border-radius: var(--radius-sm);
  cursor: pointer;
  font-size: var(--text-sm);
  color: var(--text-primary);
}
@media (hover: hover) {
  .pt-action-row:hover {
    background: rgb(var(--accent-rgb), 0.08);
  }
}
.pt-action-row--all {
  border-bottom: 1px solid var(--border);
  margin-bottom: 0.25rem;
  padding-bottom: 0.4rem;
}
.pt-action-row input[type='checkbox'] {
  margin: 0;
  cursor: pointer;
  flex-shrink: 0;
}
.pt-action-row span {
  flex: 1;
  min-width: 0;
}
.pt-action-row--off {
  opacity: 0.4;
  cursor: not-allowed;
}
.pt-action-row--off input[type='checkbox'] {
  cursor: not-allowed;
}
.pt-action-note {
  font-size: var(--text-2xs);
  color: var(--color-warning);
}
.pt-action-code {
  font-family: var(--font-mono);
  font-size: var(--text-2xs);
  color: var(--text-muted);
  background: var(--bg-secondary);
  padding: 1px 5px;
  border-radius: 3px;
}
@media (min-width: 768px) {
  .pt-action-row {
    min-height: auto;
  }
}
</style>
