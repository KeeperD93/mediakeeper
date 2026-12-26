<template>
  <canvas ref="canvas" class="yst-sparks" aria-hidden="true" />
</template>

<script setup>
import { computed, ref } from 'vue'
import { useFrames } from '@/composables/portal/useFrames'
import { yearToken } from '@/utils/portal/yearToken'

const props = defineProps({ calm: { type: Boolean, default: false } })

const FADE = 0.0095
const FALL = 0.3
const between = (low, high) => low + Math.random() * (high - low)

const canvas = ref(null)
const flying = ref(false)
let sparks = []

/** `count` of them out of a point of the window, or of its middle. */
function burst(count, x = window.innerWidth / 2, y = window.innerHeight * 0.42) {
  if (props.calm || !canvas.value) return
  canvas.value.width = window.innerWidth
  canvas.value.height = window.innerHeight
  const hues = yearToken('spark-hues')
  for (let i = 0; i < count; i++) {
    const angle = between(0, 2 * Math.PI)
    const speed = between(4, 17)
    sparks.push({
      x,
      y,
      across: Math.cos(angle) * speed,
      down: Math.sin(angle) * speed - 5,
      turn: between(0, 6),
      size: between(5, 11),
      color: `hsl(${hues[i % hues.length]} 95% 66%)`,
      left: 1,
    })
  }
  flying.value = true
}

function fly(_, steps) {
  const context = canvas.value?.getContext('2d')
  if (!context) return
  const { width, height } = canvas.value
  for (let step = 0; step < steps; step++) {
    for (const spark of sparks) {
      spark.left -= FADE
      spark.down += FALL
      spark.across *= 0.985
      spark.x += spark.across
      spark.y += spark.down
      spark.turn += 0.16
    }
  }
  sparks = props.calm ? [] : sparks.filter(spark => spark.left > 0 && spark.y < height + spark.size)
  context.clearRect(0, 0, width, height)
  for (const { x, y, turn, size, color, left } of sparks) {
    context.save()
    context.globalAlpha = Math.min(1, left * 2)
    context.translate(x, y)
    context.rotate(turn)
    context.fillStyle = color
    context.fillRect(-size / 2, -size / 3, size, size * 0.66 * Math.abs(Math.cos(turn)))
    context.restore()
  }
  flying.value = sparks.length > 0
}

useFrames(
  fly,
  computed(() => flying.value),
)
defineExpose({ burst })
</script>

<style scoped>
.yst-sparks {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
</style>
