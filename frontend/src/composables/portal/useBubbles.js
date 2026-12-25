import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useFrames } from '@/composables/portal/useFrames'

const FALL = 0.38
const DRAG = 0.992
const WALL_BOUNCE = -0.7
const FLOOR_BOUNCE = -0.55
const RESTS_UNDER = 0.9
const PUSH = 0.8
const PASSES = 12
// More than enough for every bubble to have settled.
const STEPS_TO_REST = 900
// Bubbles that lean on each other never stop trembling: they are at rest once none went
// further than that in half a second.
const REST_PX = 1
const REST_STEPS = 30
const between = (low, high) => low + Math.random() * (high - low)

/**
 * Bubbles that fall into a pool, knock against each other and can be thrown. `shares` sizes
 * them, in hundredths. `places` holds `{ x, y, r }` of each in the pool, in its own pixels.
 * `calm`: they are found where they come to rest, and a throw changes nothing.
 */
export function useBubbles(poolRef, shares, calm) {
  const places = ref([])
  let bubbles = []
  let room = { width: 0, height: 0 }
  let observer = null
  const moving = ref(false)

  const show = () => (places.value = bubbles.map(({ x, y, r }) => ({ x, y, r })))

  function drop() {
    const { offsetWidth: width, offsetHeight: height } = poolRef.value ?? {}
    if (!width || (width === room.width && height === room.height)) return
    room = { width, height }
    const sizes = shares.value.map(share => 0.075 + Math.sqrt(share) * 0.0235)
    // The two largest hold one on top of the other: none comes to rest over the title.
    const [first = 0, second = 0] = sizes.toSorted((a, b) => b - a)
    const unit = Math.min(width, height / (2 * (first + second)))
    bubbles = sizes.map((size, i) => {
      const r = unit * size
      return { r, x: between(r, width - r), y: -r - i * 70, across: between(-2, 2), down: 0 }
    })
    settleOrGo()
  }
  function settleOrGo() {
    if (calm.value) for (let i = 0; i < STEPS_TO_REST; i++) step()
    moving.value = !calm.value
    show()
  }

  function step() {
    for (const one of bubbles) {
      one.down += FALL
      one.across *= DRAG
      one.x += one.across
      one.y += one.down
      if (keepInside(one)) one.across *= WALL_BOUNCE
      if (one.y >= room.height - one.r) {
        one.down *= FLOOR_BOUNCE
        if (Math.abs(one.down) < RESTS_UNDER) one.down = 0
      }
    }
    for (let pass = 0; pass < PASSES; pass++) {
      bubbles.forEach((one, i) => bubbles.slice(i + 1).forEach(other => keepApart(one, other)))
      bubbles.forEach(keepInside)
    }
  }
  /** Whether a wall was in the way. */
  function keepInside(one) {
    const x = Math.max(one.r, Math.min(room.width - one.r, one.x))
    const hit = x !== one.x
    one.x = x
    one.y = Math.min(room.height - one.r, one.y)
    return hit
  }

  let watched = { steps: 0, from: [] }
  const watchAgain = () => (watched = { steps: 0, from: bubbles.map(({ x, y }) => ({ x, y })) })
  useFrames((_, steps) => {
    for (let i = 0; i < steps; i++) step()
    show()
    watched.steps += steps
    if (watched.steps < REST_STEPS) return
    const { from } = watched
    moving.value = bubbles.some(
      ({ x, y }, i) => !from[i] || Math.hypot(x - from[i].x, y - from[i].y) > REST_PX,
    )
    watchAgain()
  }, moving)

  /** Upwards, away from the finger: `x` is where it touched, in the pixels of the pool. */
  function toss(index, x) {
    if (calm.value) return
    const one = bubbles[index]
    one.across = (one.x - x) * 0.35 + between(-4, 4)
    one.down = -between(11, 17)
    watchAgain()
    moving.value = true
  }

  onMounted(() => {
    drop()
    if (typeof ResizeObserver === 'undefined') return
    observer = new ResizeObserver(drop)
    observer.observe(poolRef.value)
  })
  onBeforeUnmount(() => observer?.disconnect())
  watch(calm, settleOrGo)

  return { places, toss }
}

function keepApart(one, other) {
  const x = other.x - one.x
  const y = other.y - one.y
  const far = Math.hypot(x, y) || 1
  const inside = one.r + other.r - far
  if (inside <= 0) return
  const across = x / far
  const down = y / far
  one.x -= (across * inside) / 2
  one.y -= (down * inside) / 2
  other.x += (across * inside) / 2
  other.y += (down * inside) / 2
  const closing = (other.across - one.across) * across + (other.down - one.down) * down
  if (closing >= 0) return
  one.across += closing * across * PUSH
  one.down += closing * down * PUSH
  other.across -= closing * across * PUSH
  other.down -= closing * down * PUSH
}
