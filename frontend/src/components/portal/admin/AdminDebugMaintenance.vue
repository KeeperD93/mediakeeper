<template>
  <div class="pt-debug-panel">
    <AdminDebugBulkTools :achievements="achievements" @changed="$emit('changed')" />
    <AdminDebugZoneCorrection @changed="$emit('changed')" />
    <AdminDebugWatchXp @changed="$emit('changed')" />
  </div>
</template>

<script setup>
import AdminDebugBulkTools from '@/components/portal/admin/AdminDebugBulkTools.vue'
import AdminDebugWatchXp from '@/components/portal/admin/AdminDebugWatchXp.vue'
import AdminDebugZoneCorrection from '@/components/portal/admin/AdminDebugZoneCorrection.vue'

defineProps({
  achievements: { type: Array, required: true },
})
// The trophies and XP of players changed, or may have: the page reads them again.
defineEmits(['changed'])
</script>

<!-- Styles live in assets/styles/portal/admin-debug.css, under the .pt-debug root of the page. -->
