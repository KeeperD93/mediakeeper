<template>
  <div class="doub-notice" role="alert">
    {{ message }}
    <button class="doub-btn doub-btn-secondary" @click="emit('retry')">
      {{ $t('common.retry') }}
    </button>
  </div>
</template>

<script setup>
defineProps({ message: { type: String, required: true } })
const emit = defineEmits(['retry'])
</script>
