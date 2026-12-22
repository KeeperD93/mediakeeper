<template>
  <div v-if="instance?.production === false" class="mk-instance-banner" role="note">
    <FlaskConical :size="16" :stroke-width="2.2" aria-hidden="true" />
    <p>
      <strong>{{ $t('instanceBanner.title', { role: instance.role }) }}</strong>
      {{ $t('instanceBanner.text') }}
    </p>
  </div>
</template>

<script setup>
import { onMounted } from 'vue'
import { FlaskConical } from 'lucide-vue-next'
import { useInstanceRole } from '@/composables/useInstanceRole'

const { instance, load } = useInstanceRole()

onMounted(load)
</script>

<style scoped>
.mk-instance-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 16px;
  background: rgb(var(--color-warning-rgb), 0.12);
  border-bottom: 1px solid rgb(var(--color-warning-rgb), 0.3);
  color: var(--color-warning-light);
  font-size: var(--text-xs);
  line-height: var(--lh-snug);
}
.mk-instance-banner svg {
  flex-shrink: 0;
}
.mk-instance-banner p {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}
.mk-instance-banner strong {
  font-weight: var(--font-bold);
}
</style>
