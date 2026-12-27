<template>
  <Teleport to="body">
    <transition name="wn-fade">
      <div
        v-if="version"
        class="clg wn-overlay mk-modal-sheet"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        @click.self="close"
      >
        <div ref="panel" class="wn-panel mk-modal-sheet-panel" tabindex="-1">
          <ChangelogHeader
            :version="version"
            :browser="browser"
            :eyebrow="$t('changelog.whatsNew')"
            :level="2"
            :title-id="titleId"
          >
            <button class="wn-cross" type="button" :aria-label="$t('common.close')" @click="close">
              <X :size="16" />
            </button>
          </ChangelogHeader>
          <ChangelogBrowser :browser="browser" :level="3" framed />
          <div class="wn-foot">
            <button type="button" class="wn-earlier" @click="openAll">
              <History :size="14" aria-hidden="true" />
              {{ $t('changelog.earlierVersions') }}
            </button>
            <MkButton @click="close">{{ $t('common.close') }}</MkButton>
          </div>
        </div>
      </div>
    </transition>
  </Teleport>
</template>

<script setup>
// What an update brings, shown once to the administrator.
import { computed, onMounted, reactive, ref, useId } from 'vue'
import { useRouter } from 'vue-router'
import { History, X } from 'lucide-vue-next'
import ChangelogBrowser from '@/components/changelog/ChangelogBrowser.vue'
import ChangelogHeader from '@/components/changelog/ChangelogHeader.vue'
import MkButton from '@/components/common/MkButton.vue'
import { useChangelogBrowser } from '@/composables/useChangelogBrowser'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { useWhatsNew } from '@/composables/useWhatsNew'
import '@/assets/styles/changelog-looks.css'

const router = useRouter()
const { version, look, close } = useWhatsNew()
const browser = reactive(useChangelogBrowser(version))

const titleId = useId()
const panel = ref(null)
useFocusTrap({
  active: computed(() => Boolean(version.value)),
  containerRef: panel,
  initialFocusRef: panel,
  onEscape: close,
})
onMounted(look)

function openAll() {
  close()
  router.push({ name: 'changelog' })
}
</script>

<style scoped>
.wn-overlay {
  --clg-edge: var(--clg-sp-4);

  z-index: var(--z-toast);
}
.wn-panel {
  position: relative;
  display: flex;
  flex-direction: column;
  max-height: 92vh;
  padding-bottom: 0;
  border: var(--border-width) solid var(--border-strong);
  border-bottom: 0;
  outline: 0;
}
/* The handle of the sheet lies on the light of the header. */
.wn-panel::before {
  position: absolute;
  top: var(--space-2);
  left: 50%;
  z-index: 1;
  margin: 0;
  transform: translateX(-50%);
}
.wn-cross {
  position: absolute;
  top: var(--space-2);
  right: var(--space-2);
  display: grid;
  place-items: center;
  width: var(--touch-target);
  height: var(--touch-target);
  color: var(--text-muted);
  cursor: pointer;
  background: var(--surface-2);
  border: 0;
  border-radius: var(--radius-btn);
  transition: var(--transition-bg), var(--transition-color);
}
.wn-foot {
  position: sticky;
  bottom: 0;
  z-index: 2;
  display: flex;
  flex: none;
  gap: var(--space-3);
  align-items: center;
  justify-content: space-between;
  padding: var(--space-3) var(--space-4) calc(var(--space-3) + env(safe-area-inset-bottom, 0px));
  background: var(--bg-primary);
  border-top: var(--border-width) solid var(--border-default);
}
.wn-earlier {
  display: inline-flex;
  gap: var(--space-2);
  align-items: center;
  min-height: var(--touch-target);
  padding: 0 var(--space-3);
  font-family: inherit;
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  color: var(--text-muted);
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  transition: var(--transition-bg), var(--transition-color);
}
.wn-cross:focus-visible,
.wn-earlier:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
@media (hover: hover) {
  .wn-cross:hover,
  .wn-earlier:hover {
    color: var(--text-primary);
    background: var(--surface-3);
  }
}

@media (min-width: 768px) {
  .wn-overlay {
    --clg-edge: var(--clg-sp-5);
  }
  .wn-panel {
    width: min(100vw - var(--space-8) * 2, var(--container-default));
    border-bottom: var(--border-width) solid var(--border-strong);
  }
  .wn-cross {
    position: static;
    align-self: start;
    width: var(--icon-frame-md);
    height: var(--icon-frame-md);
  }
}
/* High enough: the window keeps its size, and its two columns scroll. */
@media (min-width: 768px) and (min-height: 600px) {
  .wn-panel {
    height: 90vh;
    overflow: hidden;
  }
}

.wn-fade-enter-active,
.wn-fade-leave-active {
  transition: opacity var(--duration-base) var(--ease-default);
}
.wn-fade-enter-from,
.wn-fade-leave-to {
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .wn-cross,
  .wn-earlier,
  .wn-fade-enter-active,
  .wn-fade-leave-active {
    transition: none;
  }
}
</style>
