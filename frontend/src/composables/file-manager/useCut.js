/** What was cut, until it is pasted in another folder. Nothing moves before. */
import { computed, shallowRef } from 'vue'

export function useCut() {
  const cut = shallowRef([])
  const cutPaths = computed(() => new Set(cut.value.map(line => line.path)))
  const cutThese = some => {
    if (some.length) cut.value = [...some]
  }
  const uncut = () => (cut.value = [])
  return { cut, cutPaths, cutThese, uncut }
}
