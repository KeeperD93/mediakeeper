<template>
  <div class="vmd2-collection">
    <div
      class="vmd2-collection-bg"
      :style="collection.backdrop ? { backgroundImage: `url(${collection.backdrop})` } : null"
    />
    <div class="vmd2-collection-body">
      <div class="vmd2-collection-kicker">{{ $t('portal.detail.sagaLabel') }}</div>
      <h2 class="vmd2-collection-title">{{ collection.name }}</h2>
      <p v-if="collection.overview" class="vmd2-overview vmd2-collection-overview">
        {{ collection.overview }}
      </p>
      <div class="vmd2-scroller">
        <MediaCard
          v-for="m in items"
          :key="m.tmdb_id || m.id"
          :item="m"
          width="160px"
          @select="$emit('select', $event)"
          @request="$emit('request', $event)"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import MediaCard from '@/components/portal/MediaCard.vue'

defineProps({
  collection: { type: Object, required: true },
  items: { type: Array, default: () => [] },
})
defineEmits(['select', 'request'])
</script>
