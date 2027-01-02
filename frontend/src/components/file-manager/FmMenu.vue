<template>
  <Teleport to="body">
    <div class="fm-menu-veil" @pointerdown="emit('close')" @contextmenu.prevent="emit('close')" />
    <div
      ref="panel"
      class="fm-menu"
      role="menu"
      :aria-label="label"
      tabindex="-1"
      @keydown.down.prevent="move(1)"
      @keydown.up.prevent="move(-1)"
    >
      <template v-for="(item, i) in items" :key="i">
        <hr v-if="item.isLine" class="fm-menu-line" />
        <button
          v-else
          type="button"
          role="menuitem"
          class="fm-menu-item"
          :class="{ 'fm-menu-item--danger': item.isDanger }"
          :disabled="item.isDisabled"
          @click="choose(item)"
        >
          <component :is="item.icon" :size="15" aria-hidden="true" />
          <span>{{ item.label }}</span>
          <kbd v-if="item.keys">{{ item.keys }}</kbd>
        </button>
      </template>
    </div>
  </Teleport>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { rootZoom } from '@/utils/zoom'

/** A menu opened by a right click, or by a button: at this point, or as near as the window allows. */
const props = defineProps({
  x: { type: Number, required: true },
  y: { type: Number, required: true },
  label: { type: String, required: true },
  items: { type: Array, required: true },
})
const emit = defineEmits(['close'])
const panel = ref(null)
useFocusTrap({ active: ref(true), containerRef: panel, onEscape: () => emit('close') })

onMounted(() => {
  const { offsetWidth, offsetHeight, style } = panel.value
  const zoom = rootZoom() // the admin pages are drawn smaller: a position is divided by it
  style.left = `${Math.max(0, Math.min(props.x, window.innerWidth - offsetWidth * zoom)) / zoom}px`
  style.top = `${Math.max(0, Math.min(props.y, window.innerHeight - offsetHeight * zoom)) / zoom}px`
})

function move(by) {
  const all = [...panel.value.querySelectorAll('button:not(:disabled)')]
  const at = all.indexOf(document.activeElement)
  all.at((at + by) % all.length)?.focus()
}
function choose(item) {
  emit('close')
  item.act()
}
</script>

<style scoped>
.fm-menu-veil {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
}

.fm-menu {
  position: fixed;
  z-index: var(--z-modal);
  display: grid;
  min-width: 200px;
  padding: var(--space-1);
  background: var(--overlay-bg);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-popover);
  backdrop-filter: var(--blur-md);
}

.fm-menu-item {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-height: 34px;
  padding: 0 var(--space-3);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  text-align: left;
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-menu-item:hover,
  .fm-menu-item:focus-visible {
    color: var(--text-primary);
    background: var(--surface-3);
    outline: none;
  }
}

.fm-menu-item:disabled {
  opacity: var(--opacity-disabled);
  cursor: default;
}

.fm-menu-item--danger {
  color: var(--color-error);
}

.fm-menu-item kbd {
  margin-left: auto;
  color: var(--text-muted);
  font-family: inherit;
  font-size: var(--text-xs);
}

.fm-menu-line {
  width: 100%;
  margin: var(--space-1) 0;
  border: 0;
  border-top: 1px solid var(--border-default);
}
</style>
