<template>
  <li class="rtr">
    <p class="rtr-name">
      {{ $t(trophy.name_key) }}
      <span v-if="tierText(t, trophy)" class="pt-debug-ach-tag">{{ tierText(t, trophy) }}</span>
    </p>
    <div v-if="isSecret" class="rtr-secret">
      <span>{{ $t('portal.admin.debug.recalc.secret') }}</span>
      <MkButton
        variant="ghost"
        size="sm"
        class="mk-touch-mobile"
        :aria-label="`${$t('portal.admin.debug.reveal')}, ${$t(trophy.name_key)}`"
        @click="reveal"
      >
        {{ $t('portal.admin.debug.reveal') }}
      </MkButton>
    </div>
    <p v-else-if="text" ref="textRef" class="rtr-text" tabindex="-1">{{ text }}</p>
    <label v-if="canKeep" class="rtr-keep">
      <input
        type="checkbox"
        :checked="kept"
        :aria-label="`${$t('portal.admin.debug.recalc.keep')}, ${$t(trophy.name_key)}`"
        @change="$emit('keep', $event.target.checked)"
      />
      {{ $t('portal.admin.debug.recalc.keep') }}
    </label>
  </li>
</template>

<script setup>
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { tierText } from '@/composables/portal/useTrophyCatalogue'

defineProps({
  trophy: { type: Object, required: true },
  /** Why it moves, or when it was earned. */
  text: { type: String, default: '' },
  /** Whether the text would tell how a secret trophy is earned: it is only shown once asked for. */
  isSecret: { type: Boolean, default: false },
  /** Whether it goes, and the administrator can leave it. */
  canKeep: { type: Boolean, default: false },
  kept: { type: Boolean, default: false },
})
const emit = defineEmits(['reveal', 'keep'])

const { t } = useI18n()
const textRef = ref(null)
// The button leaves as it is pressed: the text it was hiding takes the focus.
async function reveal() {
  emit('reveal')
  await nextTick()
  textRef.value?.focus()
}
</script>

<style scoped>
.rtr {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
  padding: var(--space-2) var(--space-3);
  background: var(--bg-primary);
  border-radius: var(--radius-sm);
}
.rtr-name {
  margin: 0;
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  color: var(--text-primary);
}
.rtr-text,
.rtr-secret {
  margin: 0;
  font-size: var(--text-xs);
  line-height: var(--lh-normal);
  color: var(--text-secondary);
}
.rtr-text:focus {
  outline: none;
}
.rtr-secret {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  align-items: center;
}
.rtr-keep {
  display: inline-flex;
  gap: var(--space-2);
  align-items: center;
  align-self: flex-start;
  min-height: var(--touch-target);
  font-size: var(--text-xs);
  color: var(--text-primary);
  cursor: pointer;
}
.rtr-keep input {
  width: var(--space-4);
  height: var(--space-4);
  accent-color: var(--accent-500);
}
.rtr-keep input:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
@media (min-width: 768px) {
  .rtr-keep {
    min-height: 0;
  }
}
</style>
