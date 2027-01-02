<template>
  <span role="gridcell" class="fm-new">
    <span
      v-if="canMove"
      class="fm-grip"
      draggable="true"
      :title="$t('fileManager.line.moveName')"
      @dragstart="emit('hold', $event)"
      @click.stop
    >
      <GripVertical :size="14" aria-hidden="true" />
    </span>
    <span class="fm-new-field" :class="{ 'fm-new-field--none': !one.name }">
      <input
        ref="input"
        v-model="stem"
        class="fm-new-input"
        tabindex="-1"
        maxlength="255"
        :aria-label="$t('fileManager.line.newName', { name: line.name })"
        :placeholder="
          $t(one.state === NAME_STATE.KEPT ? 'fileManager.line.kept' : 'fileManager.line.type')
        "
        @click.stop
        @dblclick.stop
        @focus="before = typedAt(line.path) ?? null"
        @keydown.esc.stop.prevent="giveUp"
        @keydown.enter.stop.prevent="emit('go', 1)"
        @keydown.down.stop.prevent="emit('go', 1)"
        @keydown.up.stop.prevent="emit('go', -1)"
      />
      <i v-if="one.name" class="fm-new-extension">{{ extension }}</i>
    </span>
    <span v-if="parts" class="fm-parts">
      <template v-for="(part, i) in parts" :key="i">
        <del v-if="part.isGone">{{ part.text }}</del>
        <ins v-else-if="part.isNew">{{ part.text }}</ins>
        <template v-else>{{ part.text }}</template>
      </template>
    </span>
  </span>
  <span role="gridcell" class="fm-state" :class="`fm-state--${one.state}`" :title="reason">
    {{ label }}
  </span>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { GripVertical } from 'lucide-vue-next'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { extensionOf } from '@/composables/file-manager/useNames'
import { NAME_STATE } from '@/constants/fileManager'
import { changesBetween } from './changes'

const props = defineProps({
  line: { type: Object, required: true },
  canMove: { type: Boolean, default: false },
})
const emit = defineEmits(['hold', 'go'])
const { named, typedAt, typeName, forgetTyped, keepName, showsChanges } = useFileManager()
const { t } = useI18n()

const extension = computed(() => extensionOf(props.line.name))
const one = computed(
  () => named.value.get(props.line.path) ?? { name: null, state: NAME_STATE.UNKNOWN },
)
const typedNow = computed(() =>
  (one.value.name ?? '').slice(0, -extension.value.length || undefined),
)
const stem = computed({
  // As it is typed, and not as it will be given: a space that ends it would go at once.
  get: () =>
    one.value.state === NAME_STATE.KEPT ? '' : (typedAt(props.line.path) ?? typedNow.value),
  set(value) {
    keepName(props.line.path, false)
    typeName(props.line.path, value)
  },
})
// What had been typed before the field was entered, if anything: Escape gives it back.
const before = ref(null)
function giveUp(event) {
  if (before.value === null) forgetTyped(props.line.path)
  else typeName(props.line.path, before.value)
  event.target.closest('.fm-line').focus()
}

const label = computed(() =>
  one.value.why ? t(`fileManager.why.${one.value.why}`) : t(`fileManager.state.${one.value.state}`),
)
const reason = computed(() => (one.value.why ? t(`fileManager.whyLong.${one.value.why}`) : ''))
const parts = computed(() =>
  showsChanges.value && one.value.name && one.value.name !== props.line.name
    ? changesBetween(props.line.name.slice(0, -extension.value.length || undefined), typedNow.value)
    : null,
)

const input = ref(null)
defineExpose({
  edit() {
    input.value.focus()
    input.value.select()
  },
})
</script>

<style scoped>
.fm-new {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
}

.fm-grip {
  position: absolute;
  left: -18px;
  display: grid;
  place-items: center;
  width: 18px;
  height: 28px;
  color: var(--text-faint);
  cursor: grab;
}

.fm-new-field {
  display: flex;
  flex: 1;
  align-items: center;
  min-width: 0;
  height: 30px;
  padding: 0 var(--space-3);
  background: var(--bg-tertiary);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-input);
}

.fm-new-field--none {
  background: none;
  border-style: dashed;
  border-color: var(--border-intense);
}

.fm-new-field:focus-within {
  border-color: var(--accent-400);
}

.fm-new-input {
  flex: 1;
  min-width: 0;
  padding: 0;
  color: var(--text-primary);
  font-size: var(--text-sm);
  text-overflow: ellipsis;
  background: none;
  border: 0;
  outline: none;
}

.fm-new-input::placeholder {
  color: var(--text-faint);
}

.fm-new-extension {
  color: var(--text-faint);
  font-size: var(--text-xs);
  font-style: normal;
}

.fm-parts {
  flex-basis: 100%;
  padding: 0 var(--space-3) var(--space-1);
  overflow-wrap: anywhere;
  color: var(--text-muted);
  font-size: var(--text-xs);
}

.fm-parts del {
  color: var(--color-error);
}

.fm-parts ins {
  color: var(--color-success);
  text-decoration: none;
}

.fm-state {
  justify-self: start;
  max-width: 100%;
  padding: 0 var(--space-2);
  overflow: hidden;
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: 1.8;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: var(--surface-3);
  border-radius: var(--radius-sm);
}

.fm-state--sure {
  color: var(--color-success);
  background: rgb(var(--color-success-rgb), 0.12);
}

.fm-state--check {
  color: var(--color-warning);
  background: rgb(var(--color-warning-rgb), 0.12);
}

.fm-state--mine {
  color: var(--accent-300);
  background: rgb(var(--accent-rgb), 0.2);
}
</style>
