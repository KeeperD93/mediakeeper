<template>
  <div class="dlf" role="alert">
    <p class="pt-debug-warn">{{ $t('common.apiError.loadFailed') }}</p>
    <MkButton
      variant="ghost"
      size="sm"
      icon="refresh-cw"
      class="mk-touch-mobile"
      @click="$emit('retry')"
    >
      {{ $t('common.retry') }}
    </MkButton>
  </div>
</template>

<script setup>
import MkButton from '@/components/common/MkButton.vue'

defineEmits(['retry'])
</script>

<style scoped>
.dlf {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
  align-items: center;
}
</style>
