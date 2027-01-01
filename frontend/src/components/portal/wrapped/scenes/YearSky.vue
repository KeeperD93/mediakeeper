<template>
  <canvas ref="canvas" class="yst-sky" aria-hidden="true" />
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useFrames } from '@/composables/portal/useFrames'
import { yearToken } from '@/utils/portal/yearToken'

// Pixels in all, in the shape of the page. Few: the browser stretches them over it, and
// light has no sharp edge to lose.
const AREA = 5760
const REACH = 42
// Share of the way to the next sky made at each step.
const PACE = 0.035
const DRIFT_MS = 6200

const props = defineProps({
  // The one whose sky it is.
  scene: { type: String, required: true },
  // Still: each scene has its sky at once, and nothing drifts.
  calm: { type: Boolean, default: false },
})

const canvas = ref(null)
let now = 0
let base = ''
let goal = []
let lights = []

const channels = hex => [1, 3, 5].map(at => parseInt(hex.slice(at, at + 2), 16))
const skyOf = scene => yearToken(`sky-${scene}`).map(channels)

function paint() {
  const context = canvas.value?.getContext('2d')
  if (!context) return
  const { width, height } = canvas.value
  context.fillStyle = base
  context.fillRect(0, 0, width, height)
  lights.forEach((light, i) => {
    const angle = now / DRIFT_MS + i * 1.7
    const x = width * (0.5 + Math.cos(angle) * 0.33 + (i - 1.5) * 0.075)
    const y = height * (0.5 + Math.sin(angle * 1.3) * 0.32)
    const glow = context.createRadialGradient(x, y, 0, x, y, REACH)
    const color = light.map(Math.round).join(', ')
    glow.addColorStop(0, `rgb(${color})`)
    glow.addColorStop(1, `rgba(${color}, 0)`)
    context.fillStyle = glow
    context.fillRect(0, 0, width, height)
  })
}

function drift(time, steps) {
  if (!steps) return
  now = time
  const part = 1 - (1 - PACE) ** steps
  lights = lights.map((light, i) => light.map((value, c) => value + (goal[i][c] - value) * part))
  paint()
}

function shape() {
  const { clientWidth, clientHeight } = canvas.value
  const ratio = clientWidth / clientHeight || 1
  canvas.value.width = Math.round(Math.sqrt(AREA * ratio))
  canvas.value.height = Math.round(Math.sqrt(AREA / ratio))
  paint()
}

onMounted(() => {
  base = yearToken('base').join(' ')
  lights = goal = skyOf(props.scene)
  shape()
  window.addEventListener('resize', shape, { passive: true })
})
onBeforeUnmount(() => window.removeEventListener('resize', shape))
watch(
  () => [props.scene, props.calm],
  () => {
    goal = skyOf(props.scene)
    if (!props.calm) return
    lights = goal
    now = 0
    paint()
  },
)
useFrames(
  drift,
  computed(() => !props.calm),
)
</script>

<style scoped>
.yst-sky {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
</style>
