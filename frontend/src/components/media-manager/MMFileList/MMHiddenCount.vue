<template>
  <span class="mm-count mm-hidden-count" role="img" :title="hint" :aria-label="hint">
    <EyeOff :size="11" />
    +{{ count }}
  </span>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { EyeOff } from 'lucide-vue-next'

/** How many entries of the open folder the list leaves out. */
const props = defineProps({ count: { type: Number, required: true } })
const { t } = useI18n()
const hint = computed(() => t('mediaManager.hiddenHint', { count: props.count }, props.count))
</script>

<style scoped>
.mm-hidden-count {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
}
</style>
