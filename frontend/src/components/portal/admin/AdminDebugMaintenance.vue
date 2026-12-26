<template>
  <div class="pt-debug-panel">
    <AdminDebugFullRecalc
      :trophies="achievements"
      :revealed="revealed"
      @reveal="id => $emit('reveal', id)"
      @changed="$emit('changed')"
    />
    <AdminDebugBulkTools :achievements="achievements" @changed="$emit('changed')" />
    <AdminDebugZoneCorrection @changed="$emit('changed')" />
  </div>
</template>

<script setup>
import AdminDebugBulkTools from '@/components/portal/admin/AdminDebugBulkTools.vue'
import AdminDebugFullRecalc from '@/components/portal/admin/AdminDebugFullRecalc.vue'
import AdminDebugZoneCorrection from '@/components/portal/admin/AdminDebugZoneCorrection.vue'

defineProps({
  achievements: { type: Array, required: true },
  /** The secret trophies the administrator asked to reveal, by id. */
  revealed: { type: Set, required: true },
})
// `changed`: the trophies and XP of players did, or may have: the page reads them again.
defineEmits(['changed', 'reveal'])
</script>

<!-- Styles live in assets/styles/portal/admin-debug.css, under the .pt-debug root of the page. -->
