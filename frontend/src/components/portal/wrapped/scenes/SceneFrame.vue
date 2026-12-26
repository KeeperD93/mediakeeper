<template>
  <section ref="scene" class="yst-scene" :aria-labelledby="id">
    <slot name="behind" />
    <div
      ref="body"
      class="yst-body"
      :class="{ 'yst-body--whole': !growing }"
      :style="{ '--yst-fit': fit }"
    >
      <h2 :id="id" class="yst-title">
        <slot name="title">
          <!-- One line of the title each; the space is for whoever hears them. -->
          <span v-for="(line, i) in title.split('\n')" :key="i" class="yst-line">
            <span :style="{ '--i': i }">{{ line }}</span>
            {{ ' ' }}
          </span>
        </slot>
      </h2>
      <slot />
    </div>
  </section>
</template>

<script setup>
import { ref, useId } from 'vue'
import { useSceneFit } from '@/composables/portal/useSceneFit'

const props = defineProps({
  title: { type: String, required: true },
  // False for a scene drawn at the size of the screen from the start.
  growing: { type: Boolean, default: true },
})

const id = useId()
const scene = ref(null)
const body = ref(null)
const fit = useSceneFit(scene, body, { growing: props.growing })
</script>
