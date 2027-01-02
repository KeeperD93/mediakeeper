<template>
  <div class="rte-pop">
    <button type="button" class="rte-btn" :class="{ active }" :title="title">
      <slot />
    </button>
    <div class="rte-palette">
      <button
        v-for="color in colors"
        :key="color.name"
        class="rte-swatch"
        :style="{ background: color.value }"
        type="button"
        :aria-label="$t(`richText.colors.${color.name}`)"
        @click="$emit('pick', color.value)"
      />
      <button
        class="rte-swatch rte-swatch--clear"
        type="button"
        :aria-label="$t('richText.colors.none')"
        @click="$emit('pick', null)"
      >
        ×
      </button>
    </div>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  /** `{ name, value }` of each colour. */
  colors: { type: Array, required: true },
  active: { type: Boolean, default: false },
})
/** The value picked, null to take the colour away. */
defineEmits(['pick'])
</script>
